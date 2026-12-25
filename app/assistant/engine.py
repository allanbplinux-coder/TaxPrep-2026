"""Local offline IRS AI Assistant engine (SQLite FTS5 BM25 + live Form 1040 diagnostics).

Design invariants:
- 100% offline, zero external dependencies, lazy-loaded (0 MB RAM until first use).
- Reads dollar amounts/caps dynamically from ``get_tax_rules(tax_year)``.
- Live profile diagnostics run strictly in RAM and NEVER emit SSNs, EINs,
  bank routing/account numbers, or street addresses.
"""
from __future__ import annotations

import ast
import copy
import difflib
import operator
import re
import sqlite3
import threading
import unicodedata
from typing import TYPE_CHECKING, Any, Optional

from app.assistant.glossary import lookup_glossary_term, suggest_glossary_chips
from app.assistant.knowledge_base import KNOWLEDGE_ENTRIES, SYNONYM_GROUPS, build_rule_vars
from app.assistant.simulator import detect_mentioned_filing_status, try_run_what_if_simulation
from app.engine.form_1040 import calculate_return
from app.engine.models import FilingStatus, TaxReturnInput
from app.engine.rules_loader import get_tax_rules

if TYPE_CHECKING:
    from app.engine.form_1040 import Form1040Result

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-/]*")
_STOPWORDS = {
    "a", "acerca", "al", "algo", "an", "and", "are", "as", "at", "be", "by", "can", "como",
    "con", "cosas", "cual", "cuales", "cuando", "cuanto", "de", "del", "dime", "disculpa", "do",
    "does", "donde", "duda", "el", "ella", "en", "es", "esa", "ese", "eso", "esta",
    "este", "esto", "estoy", "explica", "explicar", "explain", "favor", "for", "from",
    "general", "generales", "ha", "hacer", "hay", "hola", "how", "i", "if",
    "in", "is", "it", "la", "las", "le", "les", "lo", "los", "me", "meter", "mi", "mira",
    "mis", "much", "my", "necesito", "no", "o", "of", "on", "or", "oye", "para", "pasa",
    "pero", "please", "podrias", "poner", "por", "pregunta", "puede", "pueden", "puedes",
    "que", "quien", "quiero", "saber", "se", "si", "sin", "so", "sobre", "son", "su", "sus",
    "te", "tell", "tengo", "the", "this", "to", "tu", "tus", "un", "una", "unas", "uno",
    "unos", "what", "when", "where", "which", "who", "why", "with", "y", "ya", "yo",
}

_STEM_SUFFIXES = (
    # Spanish verb/noun endings (longest first)
    "andome", "iendome", "andose", "iendose", "amiento", "imiento",
    "aciones", "iciones", "andolo", "iendolo", "ando", "iendo",
    "acion", "icion", "aron", "ieron", "amos", "emos", "imos",
    "aria", "eria", "iria", "aban", "ando", "ado", "ido",
    # English inflections
    "ations", "ation", "ments", "ment", "ings", "ing", "ied", "ies", "ed",
)


def _light_stem(token: str) -> str:
    """Lightweight bilingual ES/EN stemmer for second-pass query recovery."""
    t = token.strip().lower()
    if len(t) < 5 or any(ch.isdigit() for ch in t) or "-" in t:
        return t
    for suf in _STEM_SUFFIXES:
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            return t[: -len(suf)]
    if t.endswith("es") and len(t) >= 6:
        return t[:-2]
    if t.endswith("s") and len(t) >= 5:
        return t[:-1]
    return t

# Generic words that appear inside multi-word phrases ("fecha limite", "plan de pagos",
# "state tax", "car loan") and must NEVER trigger single-word synonym expansion by themselves.
_GENERIC_PHRASE_WORDS = {
    "tax", "taxes", "impuesto", "impuestos", "income", "ingreso", "ingresos",
    "credit", "credito", "deduction", "deduccion", "deducciones", "limite", "limit",
    "cap", "tope", "fecha", "plan", "pago", "pagos", "loan", "prestamo", "box",
    "casilla", "line", "linea", "schedule", "anexo", "form", "forma", "state",
    "estatal", "estatales", "local", "earned", "ganado", "trabajo", "cash",
    "efectivo", "numero", "number", "cuenta", "account", "extra", "hours", "horas",
    "tiempo", "mayor", "adulto", "seguro", "social", "child", "qualified", "calificado",
    "net", "total", "year", "ano", "anos", "check", "revisar", "pagar", "debo",
    "puedo", "cambiar", "pc", "direct", "directo", "rate", "tasa", "tasas", "tabla",
    "edad", "age", "menor", "casa", "dinero", "estado", "estados", "persona",
}

_STATUS_LABELS = {
    "en": {
        "single": "Single",
        "mfj": "Married Filing Jointly (MFJ)",
        "mfs": "Married Filing Separately (MFS)",
        "hoh": "Head of Household (HOH)",
        "qss": "Qualifying Surviving Spouse (QSS)",
    },
    "es": {
        "single": "Soltero (Single)",
        "mfj": "Casado en Conjunto (MFJ)",
        "mfs": "Casado por Separado (MFS)",
        "hoh": "Cabeza de Familia (HOH)",
        "qss": "Cónyuge Sobreviviente (QSS)",
    },
}

# Exact IRS form/code -> topic ID boost map
_EXACT_CODE_TOPICS: dict[str, list[str]] = {
    "1098-vli": ["sch1a_car_loan"],
    "vli": ["sch1a_car_loan"],
    "1098-t": ["education_credits"],
    "8863": ["education_credits"],
    "aotc": ["education_credits"],
    "llc": ["education_credits"],
    "1098-e": ["schedule_1_adjustments"],
    "1098": ["sch_a_mortgage"],
    "1095-a": ["form_8962_aca"],
    "1095a": ["form_8962_aca"],
    "1095-b": ["form_8962_aca"],
    "1095-c": ["form_8962_aca"],
    "8962": ["form_8962_aca"],
    "8812": ["ctc_actc_8812"],
    "ctc": ["ctc_actc_8812"],
    "actc": ["ctc_actc_8812"],
    "odc": ["ctc_actc_8812"],
    "eic": ["eic"],
    "eitc": ["eic"],
    "27a": ["eic"],
    "2441": ["child_dep_care_2441"],
    "8995": ["qbi_199a"],
    "199a": ["qbi_199a"],
    "qbi": ["qbi_199a"],
    "1099-nec": ["self_employment_sch_c_se"],
    "1099-k": ["self_employment_sch_c_se"],
    "1099-misc": ["self_employment_sch_c_se"],
    "1099-b": ["capital_gains_1099b"],
    "8949": ["capital_gains_1099b"],
    "1099-int": ["interest_dividends_sch_b"],
    "1099-div": ["interest_dividends_sch_b"],
    "1099-r": ["retirement_1099r_ira"],
    "1099-g": ["gambling_unemployment"],
    "w-2g": ["gambling_unemployment"],
    "w2g": ["gambling_unemployment"],
    "ssa-1099": ["social_security_taxable"],
    "w-4": ["form_w4_1040es"],
    "w4": ["form_w4_1040es"],
    "1040-es": ["form_w4_1040es"],
    "1040es": ["form_w4_1040es"],
    "4868": ["form_4868_9465_deadlines"],
    "9465": ["form_4868_9465_deadlines"],
    "1040-x": ["amend_1040x_records"],
    "1040x": ["amend_1040x_records"],
    "w-2": ["w2_boxes"],
    "w2": ["w2_boxes"],
    "salt": ["sch_a_salt"],
    "12f": ["non_itemizer_charity"],
    "12e": ["std_deduction"],
    "tp": ["sch1a_tips"],
    "tt": ["sch1a_overtime"],
    "933": ["puerto_rico_federal_rules"],
    "ptin": ["itin_ssn_ptin"],
    "itin": ["itin_ssn_ptin"],
    "textodocx": ["app_textodocx_tools"],
    "dpapi": ["app_vault_encryption", "app_backup_lock"],
    "8332": ["marriage_divorce_custody"],
    "8958": ["community_property_states"],
    "ss-8": ["flsa_w2_vs_1099_classification"],
    "8919": ["flsa_w2_vs_1099_classification"],
    "flsa": ["flsa_w2_vs_1099_classification", "sch1a_overtime"],
    "1040-nr": ["residency_immigration_1040_vs_1040nr"],
    "1040nr": ["residency_immigration_1040_vs_1040nr"],
    "8843": ["residency_immigration_1040_vs_1040nr"],
    "709": ["home_sale_gifts_inheritance"],
    "3520": ["home_sale_gifts_inheritance"],
    "1099-da": ["zelle_venmo_cashapp_1099k_crypto"],
    "8857": ["penalties_abate_audits_deceased"],
    "1310": ["penalties_abate_audits_deceased"],
    "8829": ["home_office_deduction"],
    "280a": ["home_office_deduction"],
    "5329": ["early_401k_ira_emergency_withdrawals"],
    "72t": ["early_401k_ira_emergency_withdrawals"],
    "1099-q": ["scholarships_grants_529"],
    "529": ["scholarships_grants_529"],
    "8615": ["legal_ages_minor_vs_irs"],
    "8814": ["legal_ages_minor_vs_irs"],
    "4852": ["missing_w2_form_4852"],
    "2106": ["w2_vs_1099_work_expenses"],
}

# Short/phonetic typo repair map for common ES/EN tax misspellings (4-10 chars)
_SHORT_TYPO_MAP: dict[str, str] = {
    "uver": "uber",
    "dordash": "doordash",
    "ipoteca": "hipoteca",
    "hipotek": "hipoteca",
    "rembolso": "reembolso",
    "renbolso": "reembolso",
    "deducion": "deduccion",
    "deduciones": "deducciones",
    "propinaz": "propinas",
    "propnas": "propinas",
    "propna": "propina",
    "impesto": "impuesto",
    "impestos": "impuestos",
    "inpueto": "impuesto",
    "estndar": "estandar",
    "dependinte": "dependiente",
    "dependintes": "dependientes",
    "salrio": "salario",
    "taxs": "taxes",
    "retesion": "retencion",
    "boved": "boveda",
    "crdito": "credito",
    "miyas": "millas",
    "millage": "millaje",
    "divorsio": "divorcio",
    "proroga": "prorroga",
}

_FUZZY_SKIP_WORDS = {
    "vendo", "ganar", "tengo", "puedo", "hacer", "poner", "meter", "saber",
    "llego", "falta", "sacar", "pedir", "pagar", "deber", "quiere", "quiero",
    "puede", "donde", "cuando", "cuanto", "salio", "aplico", "aplicar",
}

_STATE_RETURN_RE = re.compile(
    r"\b(california|new york|texas|florida|illinois|georgia|new jersey|virginia|pennsylvania|ohio|massachusetts|"
    r"planilla estatal|impuesto estatal de|state tax return|state income tax return|hacienda|formulario 482|form 482|"
    r"1120|1065|s-corp|c-corp|corporation return|corporate tax)\b",
    re.IGNORECASE,
)

_GREETING_RE = re.compile(
    r"^[¿¡\s]*(?:"
    r"(?:hola|hi|hello|hey|buenos dias|buenas tardes|buenas noches|good morning|good afternoon|good evening|saludos)"
    r"(?:[\s,!?¿¡.]+(?:como estas|como te va|que tal|todo bien|como andas|how are you|how'?s it going|what'?s up|taxprep|ia|ai))?"
    r"|como estas|como te va|que tal|todo bien|how are you|how'?s it going|what'?s up"
    r"|help|ayuda"
    r")\s*[!?.]*\s*$",
    re.IGNORECASE,
)

_HOW_TO_USE_APP_RE = re.compile(
    r"\b("
    r"como uso la aplicacion|como usar la aplicacion|como se usa la aplicacion|como funciona la aplicacion|"
    r"como uso esta aplicacion|como usar esta aplicacion|como uso la app|como usar la app|como funciona la app|"
    r"como uso taxprep|como usar taxprep|como funciona taxprep|tutorial de la aplicacion|guia de la aplicacion|"
    r"how do i use the app|how do i use this app|how to use the app|how to use this app|"
    r"how does the app work|how does taxprep work|how do i use taxprep|app tutorial|app guide"
    r")\b",
    re.IGNORECASE,
)

_APP_SECURITY_RE = re.compile(
    r"\b("
    r"es seguro usar|es segura esta|es seguro taxprep|es segura la app|es segura la aplicacion|"
    r"que tan seguro|que tan segura|mis datos estan seguros|es confiable esta aplicacion|es confiable taxprep|"
    r"is this app safe|is taxprep safe|is it safe to use|is this app secure|is taxprep secure|are my data safe"
    r")\b",
    re.IGNORECASE,
)

_APP_INTERNET_RE = re.compile(
    r"\b("
    r"usa internet|usas internet|tienes internet|necesita internet|requiere internet|te conectas a internet|"
    r"funciona sin internet|trabaja sin internet|esta conectada a internet|envia datos a internet|"
    r"does this app use internet|does it use internet|does taxprep use internet|do you use internet|"
    r"require internet|need internet|are you offline|works offline|work offline"
    r")\b",
    re.IGNORECASE,
)

_AI_MODEL_IDENTITY_RE = re.compile(
    r"\b("
    r"que modelo de ia|que modelo eres|que modelo usas|cual modelo de ia|que ia eres|que tipo de ia|"
    r"eres chatgpt|eres gemini|eres claude|usas chatgpt|usas openai|usas ollama|eres un llm|"
    r"what ai model|which ai model|what model are you|which model are you|what llm|which llm|"
    r"are you chatgpt|are you gemini|are you claude|do you use ollama|do you use openai"
    r")\b",
    re.IGNORECASE,
)

_MISSING_W2_RE = re.compile(
    r"\b("
    r"no me ha llegado.*w-?2|no me llego.*w-?2|w-?2.*no me ha llegado|w-?2.*no me llego|"
    r"obtener mi w-?2|conseguir mi w-?2|donde consigo mi w-?2|no recibi mi w-?2|perdi mi w-?2|"
    r"empleador no me dio.*w-?2|missing w-?2|havent received.*w-?2|haven'?t received.*w-?2|"
    r"didnt get.*w-?2|didn'?t get.*w-?2|get my w-?2.*(?:missing|arrived|received)|how to get.*missing w-?2|form 4852"
    r")\b",
    re.IGNORECASE,
)

_GUIDED_COACH_RE = re.compile(
    r"\b("
    r"primera vez|me puedes guiar|puedes guiarme|guiame|me puedes asistir|puedes asistirme|vayas guiando|ir guiando|"
    r"(?<!como )me puedes ayudar|puedes ayudarme|ayudame a llenar|ayudame con mi|ayudame con mis|ayudame a hacer|"
    r"que debo hacer primero|que hago primero|por donde empiezo|como empiezo a llenar|no he llenado nada|aun no empiezo|todavia no empiezo|"
    r"que debo hacer despues|que hago despues|que sigue|cual es el siguiente paso|que paso sigue|siguiente paso|que hago ahora|"
    r"ya llene|ya puse|ya ingrese|ya agregue|ya subi|ya adjunte|ya termine|ya complete|ya revise|"
    r"voy a declarar como|voy a llenar como|solo tengo mi w-?2|si,? tengo mi w-?2|"
    r"first time|guide me|walk me through|assist me.*1040|(?<!how )can you help me|help me fill out|help me with my|"
    r"what should i do first|where do i start|haven'?t started|nothing entered yet|"
    r"what should i do next|what do i do next|what'?s next|whats next|next step|"
    r"i finished|i completed|i entered my|i added my|i uploaded|done with|i only have my w-?2|yes,? i have my w-?2"
    r")\b",
    re.IGNORECASE,
)

_ABOUT_HOW_TO_HELP_RE = re.compile(
    r"\b("
    r"quien eres|que eres|eres humano|eres una ia|"
    r"que puedes hacer|como funcionas|como me puedes ayudar|como te puedo ayudar|en que me puedes ayudar|"
    r"como me ayudas|como puedo empezar|como empiezo|como lleno la 1040|como llenar la 1040|como llenar el 1040|"
    r"ayudame a llenar|ayudar a llenar|guia para llenar|"
    r"who are you|what are you|are you human|"
    r"what can you do|how do you work|how can you help|how can i help|how do i start|how do i fill out.*1040|help me fill out.*1040"
    r")\b",
    re.IGNORECASE,
)

_WHAT_CAN_I_ASK_RE = re.compile(
    r"\b("
    r"que te puedo preguntar|que puedo preguntar|que preguntas puedo hacer|"
    r"temas del diccionario|ver diccionario|que contiene el diccionario|lista de temas|que temas sabes|"
    r"what can i ask|what questions can i ask|glossary topics|show glossary|what topics do you know"
    r")\b",
    re.IGNORECASE,
)

_THANKS_BYE_RE = re.compile(
    r"^[¿¡\s]*(?:muchas gracias|mil gracias|gracias|te lo agradezco|excelente|perfecto|genial|ok|okay|listo|"
    r"adios|hasta luego|nos vemos|chao|bye|goodbye|thanks|thank you|thanks a lot|awesome|great|sounds good)"
    r"(?:[\s,!.]*(?:taxprep|ia|ai|amigo|por tu ayuda|por la ayuda|for your help))?\s*[!?.]*\s*$",
    re.IGNORECASE,
)

_NON_TAX_OFFTOPIC_RE = re.compile(
    r"\b("
    r"chiste|broma|joke|riddle|adivinanza|"
    r"receta|cocinar|arroz|pizza|pasta|hamburguesa|cafe|recipe|cook|cooking|bake|baking|"
    r"clima|lluvia|llovera|temperatura|pronostico|weather|forecast|rain|"
    r"futbol|beisbol|baloncesto|nba|nfl|mlb|partido|campeon|soccer|basketball|baseball|football|sports|"
    r"cancion|musica|pelicula|serie|netflix|videojuego|anime|song|music|movie|video game|"
    r"horoscopo|astrologia|signo zodiacal|poema|cuento|novio|novia|enamorar|horoscope|poem|story|dating|"
    r"dolor de cabeza|fiebre|gripe|medicamento|receta medica|sintomas|headache|fever|medicine|symptoms|"
    r"presidente|elecciones|politica|quien es el presidente|who is the president|politics|"
    r"python|javascript|html|programar|codigo fuente|write code|programming|"
    r"perro|gato|mascota|dog|cat|pet|viajar a europa|vuelos baratos|cheap flights"
    r")\b",
    re.IGNORECASE,
)

_ANY_TAX_ANCHOR_RE = re.compile(
    r"\b(1040|irs|w-?2|1099|1098|1095|4868|9465|8962|8812|8829|8949|8995|tax|taxes|impuesto|impuestos|"
    r"contribucion|contribuciones|deduccion|deduction|credito|credit|reembolso|refund|salt|eic|ctc|actc|"
    r"schedule|anexo|boveda|vault|textodocx|taxprep|declaracion|planilla|salario|wages|agi|magi|ira|hsa|401k|"
    r"dependiente|dependent|hipoteca|mortgage|propinas|tips|overtime|horas extra)\b",
    re.IGNORECASE,
)

_PERSONAL_RE = re.compile(
    r"\b(i owe|why am i|why did i|why do i|why didn'?t i|why don'?t i|did or didn'?t i|why is my|"
    r"my refund|my tax|my taxes|my return|my profile|my deduction|my deductions|my credit|my credits|my eic|my ctc|my actc|my tips|my overtime|my salt|my schedule|my form 8962|my 1095-a|my mortgage|"
    r"this profile|this return|in my case|for my profile|"
    r"en mi caso|para mi perfil|mi perfil|este perfil|mi declaracion|mi reembolso|mi impuesto|mi impuestos|mi calculo|mi deduccion|mis deducciones|mi credito|mis creditos|mi eic|mi ctc|mi actc|mi schedule|mi form 8962|mi 1095-a|mi saldo|mi hipoteca|"
    r"por que debo|por que no califico|por que no califique|por que califique|califique o no califique|por que me salio|por que no me aplico|por que no aplico|por que no recibi|por que tengo que pagar|cuanto me toca|cuanto me van|"
    r"como puedo bajar mis impuestos|como bajar mis impuestos|como reducir mis impuestos|como pagar menos impuestos|como subir mi reembolso|como aumentar mi reembolso|optimizar mis impuestos|oportunidades de ahorro|"
    r"lower my tax(?:es)?|reduce my tax(?:es)?|increase my refund|get a bigger refund|optimize my tax(?:es)?|tax saving opportunities|"
    r"explica mi|explicame mi|revisa mi|revisa mis|compara mi|resumen de mi|revisar antes|que me falta|faltante|"
    r"explain my|summarize my|compare my|check my|double-check|before exporting)\b",
    re.IGNORECASE,
)

_FACET_LIMIT_RE = re.compile(
    r"\b(cuanto es el maximo|cual es el maximo|cuanto es el limite|cual es el limite|limite de ingreso|tope maximo|hasta cuanto|"
    r"what is the max|what is the maximum|what is the limit|income limit|what is the cap|phaseout)\b",
    re.IGNORECASE,
)

_FOLLOWUP_RE = re.compile(
    r"^[¿¡\s]*(and |y |what about |que hay de |y en mi caso|en mi caso|in my case|for my profile|para mi perfil|"
    r"me aplica|aplica para mi|aplica a mi perfil|does it apply|does that apply|explain more|explica mas|mas detalles|more details|"
    r"cuanto es el limite|cual es el limite|cuanto es el maximo|cual es el maximo|what is the limit|what is the max|what is the income limit|"
    r"how do i enter|como lo ingreso|donde lo pongo|donde va|where do i enter|where does it go|y si soy|y en |y para |y como |what if i'?m |"
    r"por que\??|why\??)\b",
    re.IGNORECASE,
)

_WHERE_TO_ENTER_RE = re.compile(
    r"\b(donde lo pongo|donde va|donde lo ingreso|como lo ingreso|en que pestana|where do i enter|where does it go|how do i enter|which tab)\b",
    re.IGNORECASE,
)

_COMPOUND_CUE_RE = re.compile(
    r"\b(y tambien|ademas de|ademas|versus|vs\.?|diferencia entre|ambos|juntos|al mismo tiempo|a la vez|"
    r"and also|as well as|difference between|compared to|both|at the same time|together)\b",
    re.IGNORECASE,
)

_STATUS_SENSITIVE_TOPICS = {
    "std_deduction",
    "sch_a_salt",
    "sch1a_tips",
    "sch1a_overtime",
    "sch1a_car_loan",
    "sch1a_senior",
    "eic",
    "non_itemizer_charity",
    "ctc_actc_8812",
    "filing_statuses",
}


def _strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text or "") if unicodedata.category(ch) != "Mn")


def _normalize(text: str) -> str:
    return _strip_accents(text).lower().strip()


def _tokenize(text: str) -> list[str]:
    norm = _normalize(text)
    return _TOKEN_RE.findall(norm)


def _fmt_money(val: float) -> str:
    return f"${float(val or 0.0):,.2f}"


class _AssistantIndex:
    """In-memory SQLite FTS5 index + fuzzy vocabulary for one tax year."""

    def __init__(self, tax_year: int) -> None:
        self.tax_year = int(tax_year)
        self.rules = get_tax_rules(self.tax_year)
        self.rule_vars = build_rule_vars(self.rules)
        self.entries: dict[str, dict[str, Any]] = {}
        self.vocab: set[str] = set()
        self.synonym_map: dict[str, set[str]] = {}

        # Build synonym lookup (only map distinctive single words or exact multi-word phrases)
        for grp in SYNONYM_GROUPS:
            norm_grp = [_normalize(term) for term in grp]
            for term in norm_grp:
                if " " in term:
                    bucket = self.synonym_map.setdefault(term, set())
                    bucket.update(norm_grp)
                else:
                    if len(term) >= 2 and term not in _STOPWORDS and term not in _GENERIC_PHRASE_WORDS:
                        bucket = self.synonym_map.setdefault(term, set())
                        bucket.update(norm_grp)

        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._lock = threading.Lock()
        self.conn.execute(
            """
            CREATE VIRTUAL TABLE kb_fts USING fts5(
                topic_id UNINDEXED,
                title,
                keywords,
                summary,
                details,
                source,
                tokenize='unicode61 remove_diacritics 2'
            )
            """
        )

        rows: list[tuple[str, str, str, str, str, str]] = []
        for raw in KNOWLEDGE_ENTRIES:
            entry = self._materialize(raw)
            self.entries[entry["id"]] = entry
            title_both = f"{entry['title_en']} {entry['title_es']}"
            summary_both = f"{entry['summary_en']} {entry['summary_es']}"
            details_both = " ".join(entry["details_en"] + entry["details_es"])
            source_both = f"{entry['source_en']} {entry['source_es']}"
            kw = entry["keywords"]
            rows.append((entry["id"], title_both, kw, summary_both, details_both, source_both))
            for tok in _tokenize(f"{title_both} {kw} {summary_both}"):
                if len(tok) >= 3 and tok not in _STOPWORDS:
                    self.vocab.add(tok)

        self.conn.executemany("INSERT INTO kb_fts VALUES (?, ?, ?, ?, ?, ?)", rows)
        self.conn.commit()
        self.vocab_list = sorted(self.vocab)

    def _fmt_str(self, template: str) -> str:
        try:
            return template.format(**self.rule_vars)
        except Exception:
            return template

    def _materialize(self, raw: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": raw["id"],
            "category": raw["category"],
            "title_en": self._fmt_str(raw["title_en"]),
            "title_es": self._fmt_str(raw["title_es"]),
            "summary_en": self._fmt_str(raw["summary_en"]),
            "summary_es": self._fmt_str(raw["summary_es"]),
            "details_en": [self._fmt_str(x) for x in raw.get("details_en", [])],
            "details_es": [self._fmt_str(x) for x in raw.get("details_es", [])],
            "source_en": self._fmt_str(raw["source_en"]),
            "source_es": self._fmt_str(raw["source_es"]),
            "keywords": raw.get("keywords", ""),
            "action": dict(raw["action"]) if raw.get("action") else None,
            "followups_en": [self._fmt_str(x) for x in raw.get("followups_en", [])],
            "followups_es": [self._fmt_str(x) for x in raw.get("followups_es", [])],
        }

    def search(self, query: str, limit: int = 3) -> list[tuple[str, float]]:
        """Hybrid search: exact IRS codes + FTS5 BM25 + bilingual synonyms + fuzzy typo repair."""
        norm_q = _normalize(query)
        raw_tokens = _tokenize(norm_q)
        content_tokens = [t for t in raw_tokens if t not in _STOPWORDS and len(t) >= 2]
        if not content_tokens:
            return []

        scores: dict[str, float] = {}

        # 1) Exact IRS code / form number boost
        for code, tids in _EXACT_CODE_TOPICS.items():
            pat = rf"(?<![a-z0-9]){re.escape(code)}(?![a-z0-9])"
            if re.search(pat, norm_q):
                for tid in tids:
                    scores[tid] = scores.get(tid, 0.0) + 14.0

        # Also boost explicit phrase mentions for high-precision routing
        phrase_boosts = {
            "schedule 1-a": ["sch1a_tips", "sch1a_overtime", "sch1a_car_loan", "sch1a_senior"],
            "schedule 1a": ["sch1a_tips", "sch1a_overtime", "sch1a_car_loan", "sch1a_senior"],
            "schedule a": ["sch_a_salt", "sch_a_mortgage"],
            "schedule b": ["interest_dividends_sch_b"],
            "schedule c": ["self_employment_sch_c_se"],
            "schedule se": ["self_employment_sch_c_se"],
            "schedule d": ["capital_gains_1099b"],
            "schedule 1": ["schedule_1_adjustments"],
            "box 12": ["w2_boxes", "sch1a_tips", "sch1a_overtime"],
            "casilla 12": ["w2_boxes", "sch1a_tips", "sch1a_overtime"],
            "menor de edad": ["legal_ages_minor_vs_irs"],
            "mayoria de edad": ["legal_ages_minor_vs_irs"],
            "age of majority": ["legal_ages_minor_vs_irs"],
            "kiddie tax": ["legal_ages_minor_vs_irs"],
            "deja de ser dependiente": ["dependents_rules", "legal_ages_minor_vs_irs"],
            "dos hipotecas": ["sch_a_mortgage"],
            "2 hipotecas": ["sch_a_mortgage"],
            "two mortgages": ["sch_a_mortgage"],
            "segunda casa": ["sch_a_mortgage"],
            "second home": ["sch_a_mortgage"],
            "custodia": ["marriage_divorce_custody"],
            "divorcio": ["marriage_divorce_custody"],
            "divorce": ["marriage_divorce_custody"],
            "child support": ["marriage_divorce_custody"],
            "alimony": ["marriage_divorce_custody"],
            "pension alimentaria": ["marriage_divorce_custody"],
            "manutencion": ["marriage_divorce_custody"],
            "propiedad ganancial": ["community_property_states"],
            "community property": ["community_property_states"],
            "oficina en casa": ["home_office_deduction"],
            "home office": ["home_office_deduction"],
            "trabajar desde casa": ["home_office_deduction"],
            "trabajo remoto": ["home_office_deduction"],
            "retiro anticipado": ["early_401k_ira_emergency_withdrawals"],
            "retiro de emergencia": ["early_401k_ira_emergency_withdrawals"],
            "retiros por emergencia": ["early_401k_ira_emergency_withdrawals"],
            "emergencia": ["early_401k_ira_emergency_withdrawals"],
            "early withdrawal": ["early_401k_ira_emergency_withdrawals"],
            "hardship": ["early_401k_ira_emergency_withdrawals"],
            "penalidad del 10": ["early_401k_ira_emergency_withdrawals"],
            "10% penalty": ["early_401k_ira_emergency_withdrawals"],
            "beca": ["scholarships_grants_529"],
            "becas": ["scholarships_grants_529"],
            "scholarship": ["scholarships_grants_529"],
            "pell grant": ["scholarships_grants_529"],
            "dos estados": ["working_two_states_federal_impact"],
            "2 estados": ["working_two_states_federal_impact"],
            "two states": ["working_two_states_federal_impact"],
            "mude de estado": ["working_two_states_federal_impact"],
            "moved states": ["working_two_states_federal_impact"],
            "otro estado": ["working_two_states_federal_impact"],
            "vender casa": ["home_sale_gifts_inheritance"],
            "venta de casa": ["home_sale_gifts_inheritance"],
            "vender mi casa": ["home_sale_gifts_inheritance"],
            "vendo mi casa": ["home_sale_gifts_inheritance"],
            "vendi mi casa": ["home_sale_gifts_inheritance"],
            "casa principal": ["home_sale_gifts_inheritance"],
            "vivienda principal": ["home_sale_gifts_inheritance"],
            "primary home": ["home_sale_gifts_inheritance"],
            "sell my home": ["home_sale_gifts_inheritance"],
            "selling my home": ["home_sale_gifts_inheritance"],
            "herencia": ["home_sale_gifts_inheritance"],
            "inheritance": ["home_sale_gifts_inheritance"],
            "regalo": ["home_sale_gifts_inheritance"],
            "gift tax": ["home_sale_gifts_inheritance"],
            "zelle": ["zelle_venmo_cashapp_1099k_crypto"],
            "venmo": ["zelle_venmo_cashapp_1099k_crypto"],
            "cashapp": ["zelle_venmo_cashapp_1099k_crypto"],
            "cash app": ["zelle_venmo_cashapp_1099k_crypto"],
            "paypal": ["zelle_venmo_cashapp_1099k_crypto"],
            "cripto": ["zelle_venmo_cashapp_1099k_crypto"],
            "crypto": ["zelle_venmo_cashapp_1099k_crypto"],
            "bitcoin": ["zelle_venmo_cashapp_1099k_crypto"],
            "fallecido": ["penalties_abate_audits_deceased"],
            "fallecio": ["penalties_abate_audits_deceased"],
            "deceased": ["penalties_abate_audits_deceased"],
            "innocent spouse": ["penalties_abate_audits_deceased"],
            "conyuge inocente": ["penalties_abate_audits_deceased"],
            "first time abate": ["penalties_abate_audits_deceased"],
            "fema": ["penalties_abate_audits_deceased"],
            "desastre": ["penalties_abate_audits_deceased"],
            "green card": ["residency_immigration_1040_vs_1040nr"],
            "presencia sustancial": ["residency_immigration_1040_vs_1040nr"],
            "substantial presence": ["residency_immigration_1040_vs_1040nr"],
            "no residente": ["residency_immigration_1040_vs_1040nr"],
            "nonresident": ["residency_immigration_1040_vs_1040nr"],
            "empleado o contratista": ["flsa_w2_vs_1099_classification"],
            "w2 vs 1099": ["flsa_w2_vs_1099_classification"],
            "w-2 vs 1099": ["flsa_w2_vs_1099_classification"],
            "w-2 o 1099": ["flsa_w2_vs_1099_classification"],
            "mal clasificado": ["flsa_w2_vs_1099_classification"],
            "misclassified": ["flsa_w2_vs_1099_classification"],
            "firma digital": ["digital_signature_irs_rules"],
            "firma electronica": ["digital_signature_irs_rules"],
            "firmar en la aplicacion": ["digital_signature_irs_rules"],
            "firmar en la app": ["digital_signature_irs_rules"],
            "firmarlo en la aplicacion": ["digital_signature_irs_rules"],
            "firmarlo en la app": ["digital_signature_irs_rules"],
            "firmo en la aplicacion": ["digital_signature_irs_rules"],
            "firmo en la app": ["digital_signature_irs_rules"],
            "debo firmar": ["digital_signature_irs_rules"],
            "firmar a mano": ["digital_signature_irs_rules"],
            "en tinta": ["digital_signature_irs_rules"],
            "digital signature": ["digital_signature_irs_rules"],
            "electronic signature": ["digital_signature_irs_rules"],
            "wet ink": ["digital_signature_irs_rules"],
            "sign in the app": ["digital_signature_irs_rules"],
            "sign my return": ["digital_signature_irs_rules"],
            "no me ha llegado": ["missing_w2_form_4852"],
            "no me llego": ["missing_w2_form_4852"],
            "missing w2": ["missing_w2_form_4852"],
            "missing w-2": ["missing_w2_form_4852"],
            "me case": ["marriage_divorce_custody", "filing_statuses"],
            "nos casamos": ["marriage_divorce_custody", "filing_statuses"],
            "got married": ["marriage_divorce_custody", "filing_statuses"],
            "tuve un bebe": ["dependents_rules", "ctc_actc_8812"],
            "nacio mi hijo": ["dependents_rules", "ctc_actc_8812"],
            "nacio mi bebe": ["dependents_rules", "ctc_actc_8812"],
            "had a baby": ["dependents_rules", "ctc_actc_8812"],
            "uber": ["self_employment_sch_c_se"],
            "doordash": ["self_employment_sch_c_se"],
            "instacart": ["self_employment_sch_c_se"],
            "lyft": ["self_employment_sch_c_se"],
            "grubhub": ["self_employment_sch_c_se"],
            "amazon flex": ["self_employment_sch_c_se"],
            "casino": ["gambling_unemployment"],
            "loteria": ["gambling_unemployment"],
            "lottery": ["gambling_unemployment"],
            "gambling": ["gambling_unemployment"],
            "vendi acciones": ["capital_gains_1099b"],
            "sold stocks": ["capital_gains_1099b"],
            "vendi cripto": ["zelle_venmo_cashapp_1099k_crypto", "capital_gains_1099b"],
            "sold crypto": ["zelle_venmo_cashapp_1099k_crypto", "capital_gains_1099b"],
            "no lleno taxes": ["penalties_abate_audits_deceased", "who_must_file"],
            "no declaro impuestos": ["penalties_abate_audits_deceased", "who_must_file"],
            "didnt file taxes": ["penalties_abate_audits_deceased", "who_must_file"],
            "me descontaron muy poco": ["form_w4_1040es"],
            "me retuvieron poco": ["form_w4_1040es"],
            "not enough withheld": ["form_w4_1040es"],
            "uniforme": ["w2_vs_1099_work_expenses"],
            "uniformes": ["w2_vs_1099_work_expenses"],
            "ropa de trabajo": ["w2_vs_1099_work_expenses"],
            "gastos de uniforme": ["w2_vs_1099_work_expenses"],
            "combustible": ["w2_vs_1099_work_expenses"],
            "gasolina": ["w2_vs_1099_work_expenses"],
            "herramientas de trabajo": ["w2_vs_1099_work_expenses"],
            "gastos de trabajo": ["w2_vs_1099_work_expenses"],
            "work clothes": ["w2_vs_1099_work_expenses"],
            "work tools": ["w2_vs_1099_work_expenses"],
            "uniforms": ["w2_vs_1099_work_expenses"],
            "work expenses": ["w2_vs_1099_work_expenses"],
            "otras deducciones": ["available_deductions_checklist"],
            "que deducciones puedo": ["available_deductions_checklist"],
            "aplicar para deducir": ["available_deductions_checklist"],
            "que puedo deducir": ["available_deductions_checklist"],
            "other deductions": ["available_deductions_checklist"],
            "what can i deduct": ["available_deductions_checklist"],
            "what deductions can i": ["available_deductions_checklist"],
            "social security": ["social_security_taxable"],
            "seguro social": ["social_security_taxable"],
            "paquete completo": ["app_export_filing"],
            "complete packet": ["app_export_filing"],
            "exporto el paquete": ["app_export_filing"],
            "exportar el paquete": ["app_export_filing"],
            "exportar pdf": ["app_export_filing"],
            "irs free file": ["app_export_filing"],
            "free file": ["app_export_filing"],
            "deduccion y credito": ["deduction_vs_credit"],
            "deduccion vs credito": ["deduction_vs_credit"],
            "deduccion o credito": ["deduction_vs_credit"],
            "deduction and credit": ["deduction_vs_credit"],
            "deduction vs credit": ["deduction_vs_credit"],
            "deduction or credit": ["deduction_vs_credit"],
            "cuanto tarda": ["irs_refund_timing_tracking"],
            "cuando llega": ["irs_refund_timing_tracking"],
            "rastreo mi reembolso": ["irs_refund_timing_tracking"],
            "rastrear mi reembolso": ["irs_refund_timing_tracking"],
            "donde esta mi reembolso": ["irs_refund_timing_tracking"],
            "wheres my refund": ["irs_refund_timing_tracking"],
            "where's my refund": ["irs_refund_timing_tracking"],
            "track my refund": ["irs_refund_timing_tracking"],
        }
        for phrase, tids in phrase_boosts.items():
            if phrase in norm_q:
                boost = 35.0 if len(tids) == 1 else 14.0
                for tid in tids:
                    scores[tid] = scores.get(tid, 0.0) + boost

        # Co-occurrence boost: comparing W-2 / employee vs. 1099 / contractor in the same query
        if re.search(r"\b(w-?2|empleado|employee)\b", norm_q) and re.search(r"\b(1099|contratista|contractor)\b", norm_q):
            scores["flsa_w2_vs_1099_classification"] = scores.get("flsa_w2_vs_1099_classification", 0.0) + 35.0

        # 2) Expand query with bilingual synonyms + phonetic/fuzzy typo correction
        expanded_terms: list[str] = []
        seen_terms: set[str] = set()

        def _add_term(term: str) -> None:
            for sub in _tokenize(term):
                if len(sub) >= 2 and sub not in _STOPWORDS and sub not in seen_terms:
                    seen_terms.add(sub)
                    expanded_terms.append(sub)

        for tok in content_tokens:
            repaired_tok = _SHORT_TYPO_MAP.get(tok, tok)
            _add_term(repaired_tok)
            if repaired_tok != tok:
                # Apply phrase boost if repaired token is a high-signal word like "uber" or "hipoteca"
                if repaired_tok in phrase_boosts:
                    for tid in phrase_boosts[repaired_tok]:
                        scores[tid] = scores.get(tid, 0.0) + 18.0
            if repaired_tok in self.synonym_map:
                for syn in self.synonym_map[repaired_tok]:
                    _add_term(syn)
            elif len(repaired_tok) >= 5 and repaired_tok not in self.vocab and repaired_tok not in _FUZZY_SKIP_WORDS and not repaired_tok.isdigit():
                cutoff = 0.80 if len(repaired_tok) >= 6 else 0.83
                close = difflib.get_close_matches(repaired_tok, self.vocab_list, n=2, cutoff=cutoff)
                for c in close:
                    _add_term(c)
                    if c in self.synonym_map:
                        for syn in self.synonym_map[c]:
                            _add_term(syn)

        # Phrase-level synonym hits (e.g. "horas extra", "cuenta propia", "seguro social")
        for syn_key, syn_vals in self.synonym_map.items():
            if " " in syn_key and syn_key in norm_q:
                for sv in syn_vals:
                    _add_term(sv)

        # 3) Run SQLite FTS5 BM25 query (weighted columns: title=6, keywords=5, summary=3, details=1.5, source=1)
        if expanded_terms:
            # Quote each token for FTS5 safety (handles hyphens like 1099-nec cleanly)
            fts_expr = " OR ".join(f'"{t.replace(chr(34), "")}"*' if len(t) >= 4 else f'"{t.replace(chr(34), "")}"' for t in expanded_terms[:28])
            with self._lock:
                try:
                    cur = self.conn.execute(
                        """
                        SELECT topic_id, bm25(kb_fts, 6.0, 5.0, 3.0, 1.5, 1.0) AS rank
                        FROM kb_fts
                        WHERE kb_fts MATCH ?
                        ORDER BY rank
                        LIMIT 8
                        """,
                        (fts_expr,),
                    )
                    for tid, rank in cur.fetchall():
                        # bm25() returns negative scores where more negative = better match
                        scores[tid] = scores.get(tid, 0.0) + max(0.5, -float(rank))
                except sqlite3.OperationalError:
                    pass

        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        return ranked[:limit]

    def search_second_pass(self, query: str, limit: int = 3) -> list[tuple[str, float]]:
        """Level 1/2 recovery search: strip filler, apply lightweight ES/EN stemming, and prefix-match FTS5."""
        raw_tokens = _tokenize(query)
        stems: list[str] = []
        seen: set[str] = set()
        for tok in raw_tokens:
            if tok in _STOPWORDS or len(tok) < 3:
                continue
            st = _light_stem(tok)
            for cand in (st, tok):
                if len(cand) >= 4 and cand not in _STOPWORDS and cand not in _GENERIC_PHRASE_WORDS and cand not in seen:
                    seen.add(cand)
                    stems.append(cand)
                    # Check if stem prefixes a synonym key (e.g. "divorc" -> "divorcio")
                    for sk, svals in self.synonym_map.items():
                        if " " not in sk and sk.startswith(cand) and len(cand) >= 4:
                            for sv in svals:
                                for sub in _tokenize(sv):
                                    if len(sub) >= 4 and sub not in _STOPWORDS and sub not in _GENERIC_PHRASE_WORDS and sub not in seen:
                                        seen.add(sub)
                                        stems.append(sub)
                            break

        if not stems:
            return []

        scores: dict[str, float] = {}
        fts_expr = " OR ".join(f'"{s.replace(chr(34), "")}"*' for s in stems[:20])
        with self._lock:
            try:
                cur = self.conn.execute(
                    """
                    SELECT topic_id, bm25(kb_fts, 6.0, 5.0, 3.0, 1.5, 1.0) AS rank
                    FROM kb_fts
                    WHERE kb_fts MATCH ?
                    ORDER BY rank
                    LIMIT 6
                    """,
                    (fts_expr,),
                )
                for tid, rank in cur.fetchall():
                    scores[tid] = scores.get(tid, 0.0) + max(0.4, -float(rank))
            except sqlite3.OperationalError:
                pass

        return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:limit]


def _topic_as_question(entry: dict[str, Any], is_es: bool) -> str:
    """Turn a knowledge base topic into a clean, clickable rephrased question chip."""
    followups = entry.get("followups_es" if is_es else "followups_en") or []
    title = (entry.get("title_es" if is_es else "title_en") or "").strip()
    clean_title = re.sub(r"\s*\([^)]*\)\s*$", "", title).strip() or title
    if is_es:
        return f"Explica: {clean_title}"
    return f"Explain: {clean_title}"


_index_lock = threading.Lock()
_index_cache: dict[int, _AssistantIndex] = {}


def _get_index(tax_year: int) -> _AssistantIndex:
    yr = int(tax_year or 2026)
    if yr in _index_cache:
        return _index_cache[yr]
    with _index_lock:
        if yr not in _index_cache:
            _index_cache[yr] = _AssistantIndex(yr)
        return _index_cache[yr]


def reset_assistant_index() -> None:
    """Release cached in-memory FTS5 indices (useful for tests or memory cleanup)."""
    with _index_lock:
        for idx in _index_cache.values():
            try:
                idx.conn.close()
            except Exception:
                pass
        _index_cache.clear()


def get_assistant_meta(tax_year: int = 2026, lang: str = "en") -> dict[str, Any]:
    """Return lightweight metadata & annual IRS update notice (without loading FTS5 index)."""
    rules = get_tax_rules(int(tax_year or 2026))
    yr = int(rules.get("tax_year", 2026))
    is_prov = bool(rules.get("is_provisional", False))
    notice_en = (
        f"Loaded IRS Federal Rules: Tax Year {yr}"
        + (" (Provisional — subject to final IRS inflation adjustments)" if is_prov else "")
        + ". IRS amounts and tax laws change every year — always verify with current official IRS publications or a licensed CPA before filing. 100% offline; educational guidance only."
    )
    notice_es = (
        f"Reglas Federales del IRS cargadas: Año Fiscal {yr}"
        + (" (Provisional — sujeto a ajustes finales del IRS)" if is_prov else "")
        + ". Los montos y leyes del IRS cambian cada año: verifique siempre con publicaciones vigentes del IRS o un CPA licenciado antes de radicar. 100 % offline; orientación informativa."
    )
    return {
        "tax_year": yr,
        "is_provisional": is_prov,
        "topic_count": len(KNOWLEDGE_ENTRIES),
        "notice_en": notice_en,
        "notice_es": notice_es,
        "notice": notice_es if str(lang).lower().startswith("es") else notice_en,
    }


def get_assistant_suggestions(tax_year: int = 2026, lang: str = "en", active_tab: str = "") -> list[str]:
    """Return contextual starter question chips tailored to the active UI tab and language."""
    is_es = str(lang or "en").lower().startswith("es")
    yr = int(tax_year or 2026)
    tab = str(active_tab or "").strip().lower()

    if is_es:
        by_tab = {
            "vault": [
                "¿Qué te puedo preguntar?",
                "¿Qué es la Bóveda de Documentos y cómo se usa?",
                "¿Cuáles documentos necesito?",
                "¿Cómo funciona el cifrado de la Bóveda?",
            ],
            "personal": [
                "Es mi primera vez, guíame paso a paso",
                "¿Qué te puedo preguntar?",
                "¿Cuáles son los 5 estados civiles federales?",
                "¿Quién califica como dependiente?",
            ],
            "income": [
                "Explica las casillas del W-2 (1, 2, 12 y 17)",
                "¿Cómo funcionan el Schedule C y el impuesto SE?",
                "¿Cómo tributan las ganancias de capital (1099-B)?",
                "Explica el resumen de mi declaración actual",
            ],
            "sch1_1a": [
                "Revisa mis deducciones Schedule 1-A en este perfil",
                f"¿Cuál es el límite de propinas y horas extra en {yr}?",
                "¿Cómo funciona la deducción de interés de auto (1098-VLI)?",
                "Explica la deducción Senior de $6,000",
            ],
            "deductions": [
                "Compara mi Deducción Estándar vs. Schedule A",
                f"¿Cuál es el límite SALT en {yr}?",
                "¿Por qué califiqué o no califiqué para EIC?",
                "Revisa mi Form 8962 / 1095-A en este perfil",
            ],
            "w4_es": [
                "¿Cómo funcionan el Form W-4 y los pagos estimados 1040-ES?",
                "¿La prórroga Form 4868 extiende el plazo para pagar?",
                "¿Cómo funciona el plan de pagos Form 9465?",
                "Explica mi reembolso o saldo en este perfil",
            ],
            "export": [
                "¿Qué debo revisar antes de exportar?",
                "Explica mi reembolso o saldo en este perfil",
                "¿Cómo funciona el Depósito Directo (Líneas 35b–35d)?",
                "¿Cómo hago un respaldo portátil .zip?",
            ],
        }
        return by_tab.get(
            tab,
            [
                "Explica mi reembolso o saldo en este perfil",
                f"¿Cuál es la Deducción Estándar y el límite SALT en {yr}?",
                "Revisa mis deducciones Schedule 1-A en este perfil",
                "¿Por qué califiqué o no califiqué para EIC?",
            ],
        )

    by_tab_en = {
        "vault": [
            "What can I ask you?",
            "What is the Document Vault and how do I use it?",
            "Which documents do I need?",
            "How does Vault encryption work?",
        ],
        "personal": [
            "It's my first time, guide me step by step",
            "What can I ask you?",
            "Explain the 5 federal filing statuses",
            "Who qualifies as a dependent?",
        ],
        "income": [
            "Explain Form W-2 boxes (1, 2, 12 & 17)",
            "How do Schedule C and Self-Employment tax work?",
            "How are capital gains (1099-B) taxed?",
            "Explain my refund or balance due in this profile",
        ],
        "sch1_1a": [
            "Check my Schedule 1-A deductions in this profile",
            f"What are the {yr} tips and overtime caps?",
            "How does the car loan interest deduction (1098-VLI) work?",
            "Explain the Senior $6,000 deduction",
        ],
        "deductions": [
            "Compare my Standard vs. Schedule A deduction",
            f"What is the SALT deduction cap for {yr}?",
            "Why did or didn't I qualify for EIC?",
            "Check my Form 8962 / 1095-A status in this profile",
        ],
        "w4_es": [
            "How do Form W-4 and 1040-ES estimated taxes work?",
            "Does Form 4868 extension give more time to pay?",
            "How does Form 9465 installment plan work?",
            "Explain my refund or balance due in this profile",
        ],
        "export": [
            "What should I double-check before exporting?",
            "Explain my refund or balance due in this profile",
            "Explain Direct Deposit requirements (Lines 35b–35d)",
            "How do I back up my data (.zip)?",
        ],
    }
    return by_tab_en.get(
        tab,
        [
            "Explain my refund or balance due in this profile",
            f"What are the {yr} Standard Deduction and SALT caps?",
            "Check my Schedule 1-A deductions in this profile",
            "Why did or didn't I qualify for EIC?",
        ],
    )


def _detect_diagnostic_kind(norm_q: str, inherited_topic: str = "") -> Optional[str]:
    """Identify which live-profile diagnostic to run (if the user asked about their own return)."""
    if re.search(
        r"\b(bajar mis impuestos|reducir mis impuestos|pagar menos impuestos|subir mi reembolso|aumentar mi reembolso|"
        r"optimizar mis impuestos|oportunidades de ahorro|lower my tax(?:es)?|reduce my tax(?:es)?|increase my refund|bigger refund|optimize my tax(?:es)?|tax saving opportunities)\b",
        norm_q,
    ):
        return "tax_optimizer"
    if re.search(r"\b(before exporting|double-check|revisar antes|que me falta|faltante|checklist|audit|errores|warnings|alertas)\b", norm_q):
        return "pre_export_check"
    if re.search(r"\b(por que|why)\b", norm_q) and re.search(r"\b(hipoteca|mortgage|1098|schedule a|detallada|itemiz|no me aplico|no aplico)\b", norm_q):
        return "why_no_mortgage_sch_a"
    if re.search(r"\b(por que|why)\b", norm_q) and re.search(r"\b(reembolso|refund|debo|owe|pagar|pay|poco|tanto|small|high)\b", norm_q):
        return "why_refund_or_owe"
    if re.search(r"\b(eic|eitc|earned income credit|ingreso del trabajo|27a)\b", norm_q):
        return "eic"
    if re.search(r"\b(ctc|actc|odc|8812|child tax|hijos|dependientes|dependents)\b", norm_q):
        return "ctc_8812"
    if re.search(r"\b(1095-a|1095a|8962|aca|obamacare|marketplace|ptc|aptc|seguro medico)\b", norm_q):
        return "form_8962"
    if re.search(r"\b(schedule 1-a|schedule 1a|1-a|tips|propinas|overtime|horas extra|tiempo extra|car loan|auto|carro|1098-vli|senior|adulto mayor)\b", norm_q):
        return "schedule_1a"
    if re.search(r"\b(standard|estandar|itemized|detallada|schedule a|salt|hipoteca|mortgage|12e|12f|deduccion|deduction)\b", norm_q):
        return "deductions_compare"
    if re.search(r"\b(schedule c|schedule se|schedule d|1099-nec|1099-b|cuenta propia|self-employ|capital gain|ganancia de capital|qbi)\b", norm_q):
        return "sch_c_se_d"
    if re.search(r"\b(refund|reembolso|owed|debo|pagar|summary|resumen|calculo|calculation|tax rate|tasa|impuesto|return|declaracion)\b", norm_q):
        return "summary_refund"

    # Inherit from prior conversation topic on short follow-ups ("¿y en mi caso?", "¿aplica a mi perfil?")
    topic_to_diag = {
        "eic": "eic",
        "ctc_actc_8812": "ctc_8812",
        "dependents_rules": "ctc_8812",
        "form_8962_aca": "form_8962",
        "sch1a_tips": "schedule_1a",
        "sch1a_overtime": "schedule_1a",
        "sch1a_car_loan": "schedule_1a",
        "sch1a_senior": "schedule_1a",
        "std_deduction": "deductions_compare",
        "sch_a_salt": "deductions_compare",
        "sch_a_mortgage": "deductions_compare",
        "non_itemizer_charity": "deductions_compare",
        "self_employment_sch_c_se": "sch_c_se_d",
        "capital_gains_1099b": "sch_c_se_d",
        "qbi_199a": "sch_c_se_d",
        "refund_owed_direct_deposit": "summary_refund",
        "tax_brackets": "summary_refund",
        "app_export_filing": "pre_export_check",
    }
    if inherited_topic and inherited_topic in topic_to_diag:
        return topic_to_diag[inherited_topic]
    if re.search(r"\b(perfil|profile)\b", norm_q):
        return "summary_refund"
    return None


def _build_live_diagnostic(
    kind: str,
    inp: TaxReturnInput,
    calc: Form1040Result,
    rules: dict[str, Any],
    lang: str,
    vault_docs: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Generate a live, privacy-safe (zero SSN/bank PII) explanation from RAM calculation state."""
    is_es = str(lang).lower().startswith("es")
    yr = int(inp.tax_year or 2026)
    fs_key = inp.filing_status.value
    fs_lbl = _STATUS_LABELS["es" if is_es else "en"].get(fs_key, fs_key.upper())
    prof = (inp.profile_name or ("Perfil Activo" if is_es else "Active Profile")).strip()

    if kind == "tax_optimizer":
        base_net = round(float(calc.line_35a_refund or 0.0) - float(calc.line_37_amount_owed or 0.0), 2)
        if float(calc.line_9_total_income or 0.0) <= 0.0:
            if is_es:
                return {
                    "topic_id": "live_tax_optimizer",
                    "title": f"Optimizador Fiscal en RAM ({prof} — {yr})",
                    "summary": "Tu perfil actual todavía tiene **$0.00 en ingresos**. Ingresa tus W-2 o 1099 en **Ingresos y Formularios** para analizar oportunidades reales de ahorro legal para tu caso.",
                    "bullets": [
                        "Una vez ingresados tus ingresos, probaré en memoria RAM (sin modificar tu perfil) opciones como IRA Tradicional, HSA, donativos Línea 12f, Schedule 1-A y Cabeza de Familia (HOH).",
                        "Nota informativa: las simulaciones del optimizador son únicamente informativas en RAM y cada deducción, crédito o estado civil requiere cumplir los requisitos oficiales del IRS.",
                    ],
                    "source": f"Optimizador Form 1040 en RAM ({yr}) + Reglas Oficiales del IRS",
                    "action": {"tab": "income", "label": "Ir a Ingresos y Formularios"},
                    "followups": ["¿Cuánto impuesto pago si gano $65,000 siendo Soltero?", "¿Cuál es la Deducción Estándar en 2026?"],
                    "live_diagnostic": True,
                }
            return {
                "topic_id": "live_tax_optimizer",
                "title": f"Live RAM Tax Optimizer ({prof} — {yr})",
                "summary": "Your active profile still has **$0.00 in income**. Enter your W-2 or 1099 forms under **Income & Forms** so I can test real legal tax-saving opportunities for your return.",
                "bullets": [
                    "Once income is entered, I will test RAM-only scenarios (without altering your saved return) including Traditional IRA, HSA, Line 12f cash charity, Schedule 1-A, and Head of Household (HOH).",
                    "Informational note: optimizer results are informational RAM simulations and each deduction, credit, or filing status requires meeting official IRS eligibility rules.",
                ],
                "source": f"Live RAM Form 1040 Optimizer ({yr}) + Official IRS Rules",
                "action": {"tab": "income", "label": "Open Income & Forms"},
                "followups": ["How much tax would I pay if I earn $65,000 as Single?", "What is the 2026 Standard Deduction?"],
                "live_diagnostic": True,
            }

        opportunities: list[tuple[float, str, str]] = []

        def _test_opt(mutator_fn, label_es: str, label_en: str) -> None:
            cand_inp = copy.deepcopy(inp)
            mutator_fn(cand_inp)
            cand_calc = calculate_return(cand_inp)
            cand_net = round(float(cand_calc.line_35a_refund or 0.0) - float(cand_calc.line_37_amount_owed or 0.0), 2)
            gain = round(cand_net - base_net, 2)
            if gain >= 1.0:
                opportunities.append((gain, label_es.format(gain=_fmt_money(gain)), label_en.format(gain=_fmt_money(gain))))

        # 1) Head of Household vs Single (only if currently Single AND has >= 1 dependent)
        if inp.filing_status == FilingStatus.SINGLE and len(inp.dependents or []) >= 1:
            _test_opt(
                lambda x: setattr(x, "filing_status", FilingStatus.HOH),
                "**Cabeza de Familia (HOH) en vez de Soltero:** mejora estimada de **+{gain}** (solo si eres soltero/considerado no casado, pagas >50 % del hogar y tienes persona calificada).",
                "**Head of Household (HOH) vs. Single:** estimated **+{gain}** benefit (only if unmarried/considered unmarried, paying >50% of household upkeep for a qualifying person).",
            )

        # 2) Traditional IRA contribution ($3,000 example) if not already maxed
        ira_cap = float(rules["schedule_1"]["ira_cap_under_50"])
        if float(inp.sch1_trad_ira_contrib_taxpayer or 0.0) < ira_cap:
            ira_test = min(3000.0, ira_cap - float(inp.sch1_trad_ira_contrib_taxpayer or 0.0))
            _test_opt(
                lambda x, a=ira_test: setattr(x, "sch1_trad_ira_contrib_taxpayer", float(x.sch1_trad_ira_contrib_taxpayer or 0.0) + a),
                f"**Aporte a IRA Tradicional ({_fmt_money(ira_test)}):** mejora estimada de **+{{gain}}** (sujeto a límites de ingreso/MAGI si tienes plan de retiro 401k laboral; plazo hasta el 15 de abril).",
                f"**Traditional IRA Contribution ({_fmt_money(ira_test)}):** estimated **+{{gain}}** benefit (subject to MAGI deductibility rules if covered by a workplace 401k; deadline April 15).",
            )

        # 3) HSA contribution ($4,400 example) if currently $0
        if float(inp.sch1_hsa_deduction_8889 or 0.0) <= 0.0:
            _test_opt(
                lambda x: setattr(x, "sch1_hsa_deduction_8889", 4400.0),
                "**Aporte a cuenta HSA ($4,400 individual, Form 8889):** mejora estimada de **+{gain}** (requiere estar inscrito en un plan médico HDHP elegible para HSA).",
                "**HSA Contribution ($4,400 self-only, Form 8889):** estimated **+{gain}** benefit (requires enrollment in an HSA-eligible High Deductible Health Plan).",
            )

        # 4) Line 12f Non-itemizer cash charity ($1,000 Single/HOH or $2,000 MFJ) if currently Standard & $0 charity
        if not calc.std_ded_detail.is_itemizing and float(inp.non_itemizer_cash_charity or 0.0) <= 0.0:
            ch_cap = float(rules["standard_deduction"]["non_itemizer_charity_cap"]["mfj" if inp.filing_status == FilingStatus.MFJ else "other"])
            _test_opt(
                lambda x, c=ch_cap: setattr(x, "non_itemizer_cash_charity", c),
                f"**Donativos en efectivo Línea 12f ({_fmt_money(ch_cap)} tope {yr}):** mejora estimada de **+{{gain}}** sin necesitar Schedule A (requiere recibos de organizaciones benéficas 501(c)(3) calificadas).",
                f"**Line 12f Non-Itemizer Cash Charity ({_fmt_money(ch_cap)} {yr} cap):** estimated **+{{gain}}** benefit without itemizing (requires cash donations with receipts to qualified 501(c)(3) charities).",
            )

        opportunities.sort(key=lambda item: item[0], reverse=True)

        if is_es:
            if opportunities:
                summary = (
                    f"Analicé tu perfil **{prof} ({fs_lbl})** en memoria RAM (Impuesto Total actual: **{_fmt_money(calc.line_24c_total_tax_with_1062)}**, "
                    f"Tramo marginal: **{calc.marginal_tax_bracket_pct:.0f} %**) y encontré **{len(opportunities)} oportunidad(es) legal(es)** con impacto real en dólares:"
                )
                bullets = [item[1] for item in opportunities]
            else:
                summary = (
                    f"Tu impuesto federal sobre el ingreso actual ya está en **{_fmt_money(calc.line_16_tax)}** "
                    f"(Ingreso tributable: **{_fmt_money(calc.line_15_taxable_income)}**), por lo que deducciones adicionales como IRA/HSA/caridad no reducirían más el impuesto sobre el ingreso."
                )
                bullets = [
                    "Verifica si calificas para créditos reembolsables como **EIC (Línea 27a)** o **ACTC (Línea 28)** y asegúrate de haber registrado todos tus dependientes con SSN válido.",
                ]
            if calc.schedule_1a.line_44_total_additional_deductions <= 0.0 and calc.line_1z_total_wages > 0.0 and inp.filing_status != FilingStatus.MFS:
                bullets.append(f"Verifica también **Schedule 1-A ({yr})**: si tu W-2 tiene Casilla 12 códigos **TP (propinas)** o **TT (horas extra)**, o pagaste interés de auto nuevo elegible (**1098-VLI**), se suman encima de tu Deducción Estándar.")
            bullets.append("**Nota informativa:** estas cifras son simulaciones temporales en memoria RAM (tu perfil guardado NO fue modificado) y cada deducción, crédito o estado civil requiere cumplir los requisitos oficiales del IRS.")
            return {
                "topic_id": "live_tax_optimizer",
                "title": f"Optimizador Fiscal en RAM ({prof} — {yr})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Optimizador Form 1040 en RAM ({yr}) + Reglas Oficiales del IRS",
                "action": {"tab": "sch1_1a", "label": "Explorar Schedule 1 y 1-A"},
                "followups": [
                    "¿Qué pasa si aporto $3,000 a una IRA tradicional?",
                    "¿Por qué debo pagar o me salió poco reembolso?",
                    "¿Cuánto más debo retener por cheque para no deber el próximo año?",
                ],
                "live_diagnostic": True,
            }

        if opportunities:
            summary = (
                f"I ran RAM-only simulations on **{prof} ({fs_lbl})** (current Total Tax: **{_fmt_money(calc.line_24c_total_tax_with_1062)}**, "
                f"Marginal bracket: **{calc.marginal_tax_bracket_pct:.0f}%**) and found **{len(opportunities)} legal tax-saving opportunity(ies)** with real dollar impact:"
            )
            bullets = [item[2] for item in opportunities]
        else:
            summary = (
                f"Your regular income tax is already **{_fmt_money(calc.line_16_tax)}** "
                f"(Taxable Income: **{_fmt_money(calc.line_15_taxable_income)}**), so extra deductions (IRA/HSA/charity) wouldn't reduce regular income tax further."
            )
            bullets = [
                "Double-check refundable credits like **EIC (Line 27a)** or **ACTC (Line 28)** and verify all qualifying dependents have valid SSNs entered.",
            ]
        if calc.schedule_1a.line_44_total_additional_deductions <= 0.0 and calc.line_1z_total_wages > 0.0 and inp.filing_status != FilingStatus.MFS:
            bullets.append(f"Also check **{yr} Schedule 1-A**: if your W-2 has Box 12 codes **TP (qualified tips)** or **TT (qualified overtime)**, or you paid eligible new-vehicle interest (**1098-VLI**), they stack on top of your Standard Deduction.")
        bullets.append("**Informational note:** these numbers are temporary RAM-only simulations (your saved return was NOT modified), and every deduction, credit, or filing status requires meeting official IRS eligibility rules.")
        return {
            "topic_id": "live_tax_optimizer",
            "title": f"Live RAM Tax Optimizer ({prof} — {yr})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live RAM Form 1040 Optimizer ({yr}) + Official IRS Rules",
            "action": {"tab": "sch1_1a", "label": "Explore Schedule 1 & 1-A"},
            "followups": [
                "What if I contribute $3,000 to a Traditional IRA?",
                "Why do I owe or have a small refund?",
                "How much extra should I withhold per paycheck so I don't owe next year?",
            ],
            "live_diagnostic": True,
        }

    if kind == "why_no_mortgage_sch_a":
        std_val = calc.std_ded_detail.standard_deduction
        sch_a = calc.schedule_a
        item_val = sch_a.line_18_total_itemized
        is_item = calc.std_ded_detail.is_itemizing
        gap = max(0.0, round(std_val - item_val, 2))
        mort_int = sch_a.line_8a_form_1098_interest_points
        pmi_val = sch_a.line_8d_mortgage_insurance
        salt_val = sch_a.line_5e_salt_limited
        if is_es:
            if is_item:
                summary = (
                    f"**¡Tu hipoteca SÍ está aplicando activamente!** Tu Schedule A detallado (**{_fmt_money(item_val)}**) supera tu Deducción Estándar (**{_fmt_money(std_val)}**) por **{_fmt_money(item_val - std_val)}**, así que TaxPrep seleccionó Schedule A automáticamente."
                )
                bullets = [
                    f"Interés hipotecario Form 1098 (L.8a): {_fmt_money(mort_int)} + Seguro hipotecario PMI (L.8d): {_fmt_money(pmi_val)}.",
                    f"Impuestos estatales/propiedad SALT aplicados (L.5e): {_fmt_money(salt_val)} (tope {_fmt_money(sch_a.salt_effective_cap)}) + Caridad Schedule A (L.15): {_fmt_money(sch_a.line_15_total_charity)}.",
                    f"Beneficio extra sobre la Deducción Estándar: {_fmt_money(item_val - std_val)} adicionales en deducciones.",
                ]
            else:
                summary = (
                    f"Tu hipoteca **SÍ se registró en Schedule A ({_fmt_money(item_val)} total)**, pero **no bajó tu impuesto** porque tu **Deducción Estándar ({_fmt_money(std_val)})** es mayor por **{_fmt_money(gap)}** — el IRS solo permite elegir la mayor de las dos."
                )
                bullets = [
                    f"Desglose actual de tu Schedule A: Interés hipotecario Form 1098 ({_fmt_money(mort_int)}) + PMI ({_fmt_money(pmi_val)}) + SALT ({_fmt_money(salt_val)}) + Caridad ({_fmt_money(sch_a.line_15_total_charity)}) = **{_fmt_money(item_val)}**.",
                    f"Brecha exacta para superar la Estándar: necesitarías **{_fmt_money(gap)} más** en gastos detallables (por ejemplo, impuestos sobre la propiedad/estatales SALT que aún no hayas ingresado, intereses de hipoteca o donativos) para que Schedule A supere los {_fmt_money(std_val)}.",
                    "Esto es una **buena noticia**: al aplicar la Deducción Estándar automáticamente, TaxPrep te ahorró más impuestos que detallar en Schedule A.",
                ]
            return {
                "topic_id": "std_deduction",
                "title": f"¿Por qué aplicó o no aplicó tu Hipoteca / Schedule A? ({prof})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Análisis Causal en RAM ({yr}) + Form 1040 Línea 12e & Schedule A",
                "action": {"tab": "deductions", "label": "Revisar Schedule A y SALT"},
                "followups": [
                    "¿Cómo puedo bajar mis impuestos legalmente en este perfil?",
                    f"¿Cuál es el límite SALT en {yr}?",
                    "Explica mi reembolso o saldo en este perfil",
                ],
                "live_diagnostic": True,
            }
        if is_item:
            summary = (
                f"**Your mortgage IS actively lowering your taxes!** Your Schedule A itemized total (**{_fmt_money(item_val)}**) beats your Standard Deduction (**{_fmt_money(std_val)}**) by **{_fmt_money(item_val - std_val)}**, so TaxPrep selected Schedule A automatically."
            )
            bullets = [
                f"Form 1098 Mortgage Interest (L.8a): {_fmt_money(mort_int)} + Mortgage Insurance PMI (L.8d): {_fmt_money(pmi_val)}.",
                f"SALT taxes applied (L.5e): {_fmt_money(salt_val)} (cap {_fmt_money(sch_a.salt_effective_cap)}) + Schedule A Charity (L.15): {_fmt_money(sch_a.line_15_total_charity)}.",
            ]
        else:
            summary = (
                f"Your mortgage **WAS recorded on Schedule A ({_fmt_money(item_val)} total)**, but it did not lower your tax because your **Standard Deduction ({_fmt_money(std_val)})** is higher by **{_fmt_money(gap)}** — the IRS lets you take whichever is larger."
            )
            bullets = [
                f"Your Schedule A breakdown: Form 1098 Interest ({_fmt_money(mort_int)}) + PMI ({_fmt_money(pmi_val)}) + SALT ({_fmt_money(salt_val)}) + Charity ({_fmt_money(sch_a.line_15_total_charity)}) = **{_fmt_money(item_val)}**.",
                f"Exact dollar gap to beat Standard: you would need **{_fmt_money(gap)} more** in itemizable expenses (such as state/property SALT taxes if not entered yet, mortgage interest, or charity) for Schedule A to exceed {_fmt_money(std_val)}.",
                "This actually saves you money: automatically applying the larger Standard Deduction gives you a better tax result than itemizing.",
            ]
        return {
            "topic_id": "std_deduction",
            "title": f"Why Did or Didn't Your Mortgage / Schedule A Apply? ({prof})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live Causal RAM Analysis ({yr}) + Form 1040 Line 12e & Schedule A",
            "action": {"tab": "deductions", "label": "Review Schedule A & SALT"},
            "followups": [
                "How can I legally lower my taxes in this profile?",
                f"What is the SALT deduction cap for {yr}?",
                "Explain my refund or balance due in this profile",
            ],
            "live_diagnostic": True,
        }

    if kind == "why_refund_or_owe":
        tax_tot = float(calc.line_24c_total_tax_with_1062 or 0.0)
        pay_tot = float(calc.line_33_total_payments or 0.0)
        wh_tot = float(calc.line_25d_total_withholding or 0.0)
        se_tax = float(calc.schedule_se.line_12_total_se_tax or 0.0)
        wages_tot = float(calc.line_1z_total_wages or 0.0)
        wh_pct = (wh_tot / wages_tot * 100.0) if wages_tot > 0 else 0.0
        causes_es: list[str] = []
        causes_en: list[str] = []

        if calc.line_37_amount_owed > 0.01:
            if se_tax > 0.01:
                causes_es.append(f"**Impuesto de Trabajo por Cuenta Propia (Schedule SE):** tus ingresos 1099/negocio generaron **{_fmt_money(se_tax)}** de impuesto SE (15.3 %) que normalmente no tiene retención automática.")
                causes_en.append(f"**Self-Employment Tax (Schedule SE):** your 1099/business income generated **{_fmt_money(se_tax)}** in SE tax (15.3%), which typically has no automatic paycheck withholding.")
            if wages_tot > 0 and wh_tot < tax_tot:
                causes_es.append(f"**Retención federal W-2 insuficiente:** te retuvieron **{_fmt_money(wh_tot)}** ({wh_pct:.1f} % de tus salarios W-2) frente a un Impuesto Total de **{_fmt_money(tax_tot)}** (diferencia cubierta por pagos/créditos: {_fmt_money(pay_tot)}).")
                causes_en.append(f"**Low Federal Withholding:** total withholding was **{_fmt_money(wh_tot)}** ({wh_pct:.1f}% of W-2 wages) against **{_fmt_money(tax_tot)}** in Total Tax (total payments & refundable credits: {_fmt_money(pay_tot)}).")
            if calc.form_8962.line_27_excess_aptc_to_sch2_1a > 0.01:
                causes_es.append(f"**Devolución de crédito médico ACA (Form 8962):** **{_fmt_money(calc.form_8962.line_27_excess_aptc_to_sch2_1a)}** sumados al impuesto por exceso de APTC adelantado.")
                causes_en.append(f"**ACA Excess APTC Repayment (Form 8962):** **{_fmt_money(calc.form_8962.line_27_excess_aptc_to_sch2_1a)}** added to tax for advance Marketplace subsidy repayment.")
            if calc.line_26_estimated_payments <= 0.0 and se_tax > 0.0:
                causes_es.append("**Pagos estimados 1040-ES en $0.00:** no se registraron pagos trimestrales para cubrir ingresos sin retención.")
                causes_en.append("**$0.00 in 1040-ES Estimated Payments:** no quarterly payments were entered to offset unwithheld income.")
        else:
            if wages_tot > 0:
                causes_es.append(f"**Relación retención vs. impuesto:** tu empleador retuvo **{_fmt_money(wh_tot)}** ({wh_pct:.1f} % de tus salarios W-2) mientras tu impuesto total neto fue **{_fmt_money(tax_tot)}** (tasa efectiva **{calc.effective_tax_rate_pct:.2f} %**, tramo marginal **{calc.marginal_tax_bracket_pct:.0f} %**).")
                causes_en.append(f"**Withholding vs. Actual Tax:** withholding was **{_fmt_money(wh_tot)}** ({wh_pct:.1f}% of W-2 wages) while net total tax was **{_fmt_money(tax_tot)}** (effective rate **{calc.effective_tax_rate_pct:.2f}%**, marginal bracket **{calc.marginal_tax_bracket_pct:.0f}%**).")
            if calc.line_19_ctc_odc + calc.line_28_actc + calc.line_27a_eic > 0:
                causes_es.append(f"**Créditos aplicados a tu favor:** CTC/ODC L.19 **{_fmt_money(calc.line_19_ctc_odc)}**, ACTC L.28 **{_fmt_money(calc.line_28_actc)}** y EIC L.27a **{_fmt_money(calc.line_27a_eic)}**.")
                causes_en.append(f"**Credits helping your return:** CTC/ODC L.19 **{_fmt_money(calc.line_19_ctc_odc)}**, ACTC L.28 **{_fmt_money(calc.line_28_actc)}**, and EIC L.27a **{_fmt_money(calc.line_27a_eic)}**.")
            if calc.line_35a_refund > 0 and calc.line_35a_refund < 500:
                causes_es.append("Un reembolso pequeño significa que tu retención estuvo **casi exacta**: en vez de prestarle dinero sin intereses al IRS durante el año, recibiste casi todo tu dinero en tus cheques.")
                causes_en.append("A small refund actually means your withholding was **nearly spot-on**: instead of giving the IRS an interest-free loan all year, you kept more money in every paycheck.")

        if is_es:
            summary = (
                f"**Diagnóstico causal ({prof}):** {'Debes **' + _fmt_money(calc.line_37_amount_owed) + '**' if calc.line_37_amount_owed > 0 else 'Tu reembolso es de **' + _fmt_money(calc.line_35a_refund) + '**' if calc.line_35a_refund > 0 else 'Tu balance es **$0.00**'} porque tu **Impuesto Total (L.24c: {_fmt_money(tax_tot)})** se compara contra tus **Pagos y Créditos Reembolsables (L.33: {_fmt_money(pay_tot)})**."
            )
            return {
                "topic_id": "refund_owed_direct_deposit",
                "title": f"¿Por qué tienes este reembolso o saldo? ({prof} — {yr})",
                "summary": summary,
                "bullets": causes_es or [f"Ingreso Tributable L.15: {_fmt_money(calc.line_15_taxable_income)} → Impuesto Total L.24c: {_fmt_money(tax_tot)} vs. Pagos L.33: {_fmt_money(pay_tot)}."],
                "source": f"Análisis Causal en RAM ({yr}) + Form 1040 Líneas 15–37",
                "action": {"tab": "inspector", "label": "Abrir Resumen 1040"},
                "followups": [
                    "¿Cómo puedo bajar mis impuestos legalmente en este perfil?",
                    "¿Cuánto más debo retener por cheque para no deber el próximo año?",
                    "Compara mi Deducción Estándar vs. Schedule A",
                ],
                "live_diagnostic": True,
            }
        summary = (
            f"**Causal breakdown ({prof}):** {'You owe **' + _fmt_money(calc.line_37_amount_owed) + '**' if calc.line_37_amount_owed > 0 else 'Your refund is **' + _fmt_money(calc.line_35a_refund) + '**' if calc.line_35a_refund > 0 else 'Your balance is **$0.00**'} because **Total Tax (L.24c: {_fmt_money(tax_tot)})** is offset against **Payments & Refundable Credits (L.33: {_fmt_money(pay_tot)})**."
        )
        return {
            "topic_id": "refund_owed_direct_deposit",
            "title": f"Why Do You Have This Refund or Balance Due? ({prof} — {yr})",
            "summary": summary,
            "bullets": causes_en or [f"Taxable Income L.15: {_fmt_money(calc.line_15_taxable_income)} → Total Tax L.24c: {_fmt_money(tax_tot)} vs. Payments L.33: {_fmt_money(pay_tot)}."],
            "source": f"Live Causal RAM Analysis ({yr}) + Form 1040 Lines 15–37",
            "action": {"tab": "inspector", "label": "Open 1040 Summary"},
            "followups": [
                "How can I legally lower my taxes in this profile?",
                "How much extra should I withhold per paycheck so I don't owe next year?",
                "Compare my Standard vs. Schedule A deduction",
            ],
            "live_diagnostic": True,
        }

    if kind == "deductions_compare":
        std_val = calc.std_ded_detail.standard_deduction
        sch_a = calc.schedule_a
        item_val = sch_a.line_18_total_itemized
        is_item = calc.std_ded_detail.is_itemizing
        diff = abs(std_val - item_val)
        if is_es:
            winner = f"Se aplicó **Schedule A (Detallada: {_fmt_money(item_val)})** porque supera tu Deducción Estándar ({_fmt_money(std_val)}) por {_fmt_money(diff)}." if is_item else f"Se aplicó la **Deducción Estándar ({_fmt_money(std_val)})** porque supera tu total detallado en Schedule A ({_fmt_money(item_val)}) por {_fmt_money(diff)}."
            bullets = [
                f"Estado civil ({yr}): {fs_lbl} — Deducción Estándar calculada: {_fmt_money(std_val)}.",
                f"Schedule A detallado: {_fmt_money(item_val)} (SALT aplicado Línea 5e: {_fmt_money(sch_a.line_5e_salt_limited)} de un tope de {_fmt_money(sch_a.salt_effective_cap)}; Interés hipotecario Línea 8a: {_fmt_money(sch_a.line_8a_form_1098_interest_points)}; Caridad Schedule A: {_fmt_money(sch_a.line_15_total_charity)}).",
                f"Línea 12f (Donativos en efectivo para no detallantes): {_fmt_money(calc.line_12f_non_itemizer_charity)}.",
                f"Línea 13a (Schedule 1-A adicional): {_fmt_money(calc.line_13a_sch1a_deductions)} — se suma aparte a la Línea 12e para un total de deducciones Línea 14 de {_fmt_money(calc.line_14_total_deductions)}.",
            ]
            return {
                "topic_id": "std_deduction",
                "title": f"Diagnóstico en Vivo: Estándar vs. Schedule A ({prof})",
                "summary": winner,
                "bullets": bullets,
                "source": f"Cálculo en vivo RAM ({yr}) + Instrucciones Form 1040 Línea 12e & Schedule A",
                "action": {"tab": "deductions", "label": "Ir a Deducciones y Schedule A"},
                "followups": ["Explica mi reembolso o saldo en este perfil", "Revisa mis deducciones Schedule 1-A en este perfil", f"¿Cuál es el límite SALT en {yr}?"],
                "live_diagnostic": True,
            }
        winner = f"**Schedule A Itemized ({_fmt_money(item_val)})** was applied because it beats your Standard Deduction ({_fmt_money(std_val)}) by {_fmt_money(diff)}." if is_item else f"**Standard Deduction ({_fmt_money(std_val)})** was applied because it beats your Schedule A itemized total ({_fmt_money(item_val)}) by {_fmt_money(diff)}."
        bullets = [
            f"Filing status ({yr}): {fs_lbl} — Computed Standard Deduction: {_fmt_money(std_val)}.",
            f"Schedule A total: {_fmt_money(item_val)} (SALT applied Line 5e: {_fmt_money(sch_a.line_5e_salt_limited)} under {_fmt_money(sch_a.salt_effective_cap)} cap; Mortgage interest Line 8a: {_fmt_money(sch_a.line_8a_form_1098_interest_points)}; Schedule A charity: {_fmt_money(sch_a.line_15_total_charity)}).",
            f"Line 12f (Non-itemizer cash charity): {_fmt_money(calc.line_12f_non_itemizer_charity)}.",
            f"Line 13a (Schedule 1-A extra deductions): {_fmt_money(calc.line_13a_sch1a_deductions)} — stacked on top of Line 12e for Line 14 Total Deductions of {_fmt_money(calc.line_14_total_deductions)}.",
        ]
        return {
            "topic_id": "std_deduction",
            "title": f"Live Diagnostic: Standard vs. Schedule A ({prof})",
            "summary": winner,
            "bullets": bullets,
            "source": f"Live RAM Calculation ({yr}) + IRS Form 1040 Line 12e & Schedule A Instructions",
            "action": {"tab": "deductions", "label": "Open Deductions & Schedule A"},
            "followups": ["Explain my refund or balance due in this profile", "Check my Schedule 1-A deductions in this profile", f"What is the SALT deduction cap for {yr}?"],
            "live_diagnostic": True,
        }

    if kind == "schedule_1a":
        s1a = calc.schedule_1a
        s1a_r = rules["schedule_1a"]
        tips_cap = float(s1a_r["tips_cap"])
        ot_cap = float(s1a_r["ot_cap"]["mfj" if inp.filing_status == FilingStatus.MFJ else "other"])
        car_cap = float(s1a_r["car_cap"])
        if is_es:
            summary = f"Tu **Schedule 1-A ({yr})** está reduciendo el ingreso tributable en **{_fmt_money(s1a.line_44_total_additional_deductions)}** (Form 1040 Línea 13a) con un AGI de {_fmt_money(calc.line_11b_agi)} ({fs_lbl})."
            bullets = [
                f"Parte II — Propinas calificadas: {_fmt_money(s1a.line_15_tips_deduction)} aplicados (tope anual {_fmt_money(tips_cap)}; margen disponible: {_fmt_money(max(0.0, tips_cap - s1a.line_15_tips_deduction))}).",
                f"Parte III — Horas extra calificadas: {_fmt_money(s1a.line_27_overtime_deduction)} aplicados (tope {_fmt_money(ot_cap)}; margen disponible: {_fmt_money(max(0.0, ot_cap - s1a.line_27_overtime_deduction))}).",
                f"Parte IV — Interés de préstamo de auto: {_fmt_money(s1a.line_36_car_interest_deduction)} aplicados (tope {_fmt_money(car_cap)}).",
                f"Parte V — Deducción Adulto Mayor 65+: {_fmt_money(s1a.line_43_senior_deduction)} aplicados.",
            ]
            if inp.filing_status == FilingStatus.MFS:
                bullets.append("Aviso MFS: Casado por Separado (MFS) no califica para Propinas (Parte II), Horas Extra (Parte III) ni Adulto Mayor (Parte V); solo puede aplicar Interés de Auto (Parte IV).")
            return {
                "topic_id": "sch1a_tips",
                "title": f"Diagnóstico en Vivo: Schedule 1-A ({prof})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Cálculo en vivo RAM ({yr}) + Instrucciones IRS Schedule 1-A (Línea 44 → Form 1040 Línea 13a)",
                "action": {"tab": "sch1_1a", "label": "Ir a Schedules 1 y 1-A"},
                "followups": ["Explica mi reembolso o saldo en este perfil", "¿Dónde ingreso la casilla 12 código TP del W-2?", "Compara mi Deducción Estándar vs. Schedule A"],
                "live_diagnostic": True,
            }
        summary = f"Your **{yr} Schedule 1-A** reduces taxable income by **{_fmt_money(s1a.line_44_total_additional_deductions)}** (Form 1040 Line 13a) at an AGI of {_fmt_money(calc.line_11b_agi)} ({fs_lbl})."
        bullets = [
            f"Part II — Qualified Tips: {_fmt_money(s1a.line_15_tips_deduction)} applied (cap {_fmt_money(tips_cap)}; remaining headroom: {_fmt_money(max(0.0, tips_cap - s1a.line_15_tips_deduction))}).",
            f"Part III — Qualified Overtime: {_fmt_money(s1a.line_27_overtime_deduction)} applied (cap {_fmt_money(ot_cap)}; remaining headroom: {_fmt_money(max(0.0, ot_cap - s1a.line_27_overtime_deduction))}).",
            f"Part IV — Vehicle Loan Interest: {_fmt_money(s1a.line_36_car_interest_deduction)} applied (cap {_fmt_money(car_cap)}).",
            f"Part V — Enhanced Senior 65+ Deduction: {_fmt_money(s1a.line_43_senior_deduction)} applied.",
        ]
        if inp.filing_status == FilingStatus.MFS:
            bullets.append("MFS Note: Married Filing Separately is ineligible for Tips (Part II), Overtime (Part III), and Senior (Part V); only Car Loan Interest (Part IV) can apply.")
        return {
            "topic_id": "sch1a_tips",
            "title": f"Live Diagnostic: Schedule 1-A ({prof})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live RAM Calculation ({yr}) + IRS Schedule 1-A Instructions (Line 44 → Form 1040 Line 13a)",
            "action": {"tab": "sch1_1a", "label": "Open Schedules 1 & 1-A"},
            "followups": ["Explain my refund or balance due in this profile", "Where do I enter W-2 Box 12 code TP?", "Compare my Standard vs. Schedule A deduction"],
            "live_diagnostic": True,
        }

    if kind == "eic":
        ed = calc.eic_detail
        inv_lim = float(rules["eic"]["investment_limit"])
        n_kids = int(getattr(ed, "qualifying_children_count", 0))
        inv_inc = float(getattr(ed, "investment_income", 0.0))
        earned = float(getattr(ed, "earned_income", 0.0))
        reason = str(getattr(ed, "reason", "") or "").strip()
        if is_es:
            if calc.line_27a_eic > 0:
                summary = f"¡Calificas para **{_fmt_money(calc.line_27a_eic)}** de Crédito por Ingreso del Trabajo (EIC — Form 1040 Línea 27a) con {n_kids} hijo(s) calificado(s)!"
            else:
                summary = f"Tu EIC actual (Línea 27a) es **$0.00**. Motivo detectado: {reason or 'no se cumplen todos los umbrales de ingreso/elegibilidad del IRS para este año'}."
            bullets = [
                f"Estado civil: {fs_lbl} | Hijos calificados para EIC: {n_kids}.",
                f"Ingreso ganado calculado: {_fmt_money(earned)} | AGI (Línea 11b): {_fmt_money(calc.line_11b_agi)}.",
                f"Ingreso de inversiones: {_fmt_money(inv_inc)} (límite máximo {yr}: {_fmt_money(inv_lim)}).",
            ]
            return {
                "topic_id": "eic",
                "title": f"Diagnóstico en Vivo: EIC ({prof})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Cálculo en vivo RAM ({yr}) + IRS Pub. 596 & Form 1040 Línea 27a",
                "action": {"tab": "deductions", "label": "Ir a Deducciones y Créditos"},
                "followups": ["Explica mi CTC / ACTC en este perfil", "Explica mi reembolso o saldo en este perfil", f"¿Cuáles son los límites de EIC en {yr}?"],
                "live_diagnostic": True,
            }
        if calc.line_27a_eic > 0:
            summary = f"You qualify for **{_fmt_money(calc.line_27a_eic)}** in Earned Income Credit (EIC — Form 1040 Line 27a) with {n_kids} qualifying child(ren)!"
        else:
            summary = f"Your current EIC (Line 27a) is **$0.00**. Detected reason: {reason or 'current income, filing status, or qualifying criteria do not meet IRS EIC thresholds'}."
        bullets = [
            f"Filing status: {fs_lbl} | EIC qualifying children: {n_kids}.",
            f"Computed earned income: {_fmt_money(earned)} | AGI (Line 11b): {_fmt_money(calc.line_11b_agi)}.",
            f"Investment income: {_fmt_money(inv_inc)} ({yr} max limit: {_fmt_money(inv_lim)}).",
        ]
        return {
            "topic_id": "eic",
            "title": f"Live Diagnostic: Earned Income Credit ({prof})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live RAM Calculation ({yr}) + IRS Pub. 596 & Form 1040 Line 27a",
            "action": {"tab": "deductions", "label": "Open Deductions & Credits"},
            "followups": ["Explain my CTC / ACTC in this profile", "Explain my refund or balance due in this profile", f"What are the {yr} EIC limits?"],
            "live_diagnostic": True,
        }

    if kind == "ctc_8812":
        s8 = calc.schedule_8812
        ctc_cnt = sum(1 for d in calc.dependent_summary if d.get("ctc"))
        odc_cnt = sum(1 for d in calc.dependent_summary if d.get("odc"))
        ctc_reasons_es: list[str] = []
        ctc_reasons_en: list[str] = []
        if len(calc.dependent_summary) == 0:
            ctc_reasons_es.append("Motivo principal: no hay ningún dependiente registrado todavía en **Datos Personales y Dependientes**.")
            ctc_reasons_en.append("Primary reason: no dependents are currently entered under **Personal & Dependents**.")
        else:
            no_ssn_cnt = sum(1 for dep in (inp.dependents or []) if not dep.has_valid_ssn)
            if no_ssn_cnt > 0:
                ctc_reasons_es.append(f"Hay {no_ssn_cnt} dependiente(s) sin la casilla de **SSN válido para trabajar** marcada (el CTC de $2,200 exige SSN válido antes de la fecha límite; sin él solo puede aplicar ODC de $500).")
                ctc_reasons_en.append(f"{no_ssn_cnt} dependent(s) do not have **valid work-authorized SSN** checked (the $2,200 CTC requires a valid SSN; otherwise only the $500 ODC may apply).")
            if ctc_cnt == 0 and odc_cnt > 0:
                ctc_reasons_es.append("Tus dependientes tienen **17 años o más** (o no cumplen criterio de hijo menor de 17), por lo que califican al **ODC de $500** en vez del CTC de $2,200.")
                ctc_reasons_en.append("Your dependents are **age 17 or older** (or outside the under-17 child rule), so they qualify for the **$500 ODC** instead of the $2,200 CTC.")
            if s8.line_11_reduction > 0:
                ctc_reasons_es.append(f"Tu crédito se redujo en **{_fmt_money(s8.line_11_reduction)}** por superar el umbral de MAGI ($200,000 / $400,000 MFJ).")
                ctc_reasons_en.append(f"Your credit was reduced by **{_fmt_money(s8.line_11_reduction)}** due to MAGI phaseout above $200,000 ($400,000 MFJ).")
        if is_es:
            summary = f"Schedule 8812 otorga **{_fmt_money(calc.line_19_ctc_odc)}** no reembolsable (Línea 19) y **{_fmt_money(calc.line_28_actc)}** reembolsable ACTC (Línea 28) — total **{_fmt_money(calc.line_19_ctc_odc + calc.line_28_actc)}**."
            bullets = [
                f"Dependientes registrados: {len(calc.dependent_summary)} ({ctc_cnt} califican a CTC <17 con SSN válido, {odc_cnt} califican a ODC de $500).",
                *ctc_reasons_es,
                f"Crédito bruto antes de reducción: {_fmt_money(s8.line_8_total_gross)} | Reducción por MAGI alto: {_fmt_money(s8.line_11_reduction)}.",
                f"Crédito neto no reembolsable aplicado contra el impuesto (Línea 19): {_fmt_money(calc.line_19_ctc_odc)} | ACTC reembolsable (Línea 28): {_fmt_money(calc.line_28_actc)}.",
            ]
            return {
                "topic_id": "ctc_actc_8812",
                "title": f"Diagnóstico en Vivo: Crédito por Hijos Schedule 8812 ({prof})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Cálculo en vivo RAM ({yr}) + Instrucciones IRS Schedule 8812",
                "action": {"tab": "personal", "label": "Revisar Dependientes"},
                "followups": ["¿Por qué califiqué o no califiqué para EIC?", "Explica mi reembolso o saldo en este perfil"],
                "live_diagnostic": True,
            }
        summary = f"Schedule 8812 provides **{_fmt_money(calc.line_19_ctc_odc)}** nonrefundable (Line 19) and **{_fmt_money(calc.line_28_actc)}** refundable ACTC (Line 28) — total **{_fmt_money(calc.line_19_ctc_odc + calc.line_28_actc)}**."
        bullets = [
            f"Dependents entered: {len(calc.dependent_summary)} ({ctc_cnt} qualifying for CTC <17 with valid SSN, {odc_cnt} qualifying for $500 ODC).",
            *ctc_reasons_en,
            f"Initial credit before phaseout: {_fmt_money(s8.line_8_total_gross)} | MAGI phaseout reduction: {_fmt_money(s8.line_11_reduction)}.",
            f"Nonrefundable credit applied to tax (Line 19): {_fmt_money(calc.line_19_ctc_odc)} | Refundable ACTC (Line 28): {_fmt_money(calc.line_28_actc)}.",
        ]
        return {
            "topic_id": "ctc_actc_8812",
            "title": f"Live Diagnostic: Child Tax Credit Schedule 8812 ({prof})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live RAM Calculation ({yr}) + IRS Schedule 8812 Instructions",
            "action": {"tab": "personal", "label": "Review Dependents"},
            "followups": ["Why did or didn't I qualify for EIC?", "Explain my refund or balance due in this profile"],
            "live_diagnostic": True,
        }

    if kind == "form_8962":
        f89 = calc.form_8962
        if is_es:
            if not f89.has_1095a:
                summary = "Este perfil no tiene ningún **Form 1095-A** registrado, por lo que el **Form 8962** no aplica actualmente."
                bullets = ["Si tú o un dependiente tuvieron seguro médico del Mercado (Healthcare.gov / ACA), adjunta el PDF 1095-A en la Bóveda o ingrésalo en Deducciones y Créditos."]
            else:
                summary = f"Form 8962 activo: Ingreso del hogar al **{f89.line_5_fpl_pct}% FPL** | Crédito Neto PTC (Schedule 3): **{_fmt_money(f89.line_26_net_ptc_to_sch3_9)}** | Exceso APTC a devolver (Schedule 2): **{_fmt_money(f89.line_27_excess_aptc_to_sch2_1a)}**."
                bullets = [
                    f"Tamaño de familia fiscal: {f89.line_1_family_size} | Ingreso del hogar (Línea 3): {_fmt_money(f89.line_3_household_income)}.",
                    f"PTC permitido anual (Línea 24): {_fmt_money(f89.line_24_total_ptc)} | APTC adelantado (Línea 25): {_fmt_money(f89.line_25_total_aptc)}.",
                ]
            return {
                "topic_id": "form_8962_aca",
                "title": f"Diagnóstico en Vivo: Form 8962 / 1095-A ({prof})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Cálculo en vivo RAM ({yr}) + Instrucciones IRS Form 8962",
                "action": {"tab": "deductions", "label": "Ir a Form 8962 / Créditos"},
                "followups": ["Explica mi reembolso o saldo en este perfil", "¿Cuál es la diferencia entre 1095-A y 1095-C?"],
                "live_diagnostic": True,
            }
        if not f89.has_1095a:
            summary = "No **Form 1095-A** is entered for this profile, so **Form 8962** is currently inactive."
            bullets = ["If anyone on this return had Marketplace (ACA / Healthcare.gov) health coverage, attach your 1095-A PDF in the Vault or enter it under Deductions & Credits."]
        else:
            summary = f"Form 8962 active: Household income at **{f89.line_5_fpl_pct}% FPL** | Net PTC (Schedule 3): **{_fmt_money(f89.line_26_net_ptc_to_sch3_9)}** | Excess APTC Repayment (Schedule 2): **{_fmt_money(f89.line_27_excess_aptc_to_sch2_1a)}**."
            bullets = [
                f"Tax family size: {f89.line_1_family_size} | Household income (Line 3): {_fmt_money(f89.line_3_household_income)}.",
                f"Allowed annual PTC (Line 24): {_fmt_money(f89.line_24_total_ptc)} | Advance PTC paid (Line 25): {_fmt_money(f89.line_25_total_aptc)}.",
            ]
        return {
            "topic_id": "form_8962_aca",
            "title": f"Live Diagnostic: Form 8962 / 1095-A ({prof})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live RAM Calculation ({yr}) + IRS Form 8962 Instructions",
            "action": {"tab": "deductions", "label": "Open Form 8962 / Credits"},
            "followups": ["Explain my refund or balance due in this profile", "What is the difference between 1095-A and 1095-C?"],
            "live_diagnostic": True,
        }

    if kind == "sch_c_se_d":
        sc = calc.schedule_c
        sse = calc.schedule_se
        sd = calc.schedule_d
        if is_es:
            summary = f"Negocio (Schedule C) ganancia neta: **{_fmt_money(sc.line_31_net_profit_or_loss)}** | Impuesto SE (Schedule SE): **{_fmt_money(sse.line_12_total_se_tax)}** | Deducción QBI (Línea 13b): **{_fmt_money(calc.line_13b_qbi_deduction)}**."
            bullets = [
                f"Schedule C ingresos brutos: {_fmt_money(sc.line_7_gross_income)} | Gastos totales: {_fmt_money(sc.line_28_total_expenses)}.",
                f"Ajuste automático del 50 % del impuesto SE (Schedule 1): {_fmt_money(sse.line_13_half_deduction)}.",
                f"Ganancia/Pérdida neta de capital (Schedule D / Línea 7a): {_fmt_money(calc.line_7a_cap_gain_or_loss)} (combinado Línea 16: {_fmt_money(sd.line_16_combined)}).",
            ]
            return {
                "topic_id": "self_employment_sch_c_se",
                "title": f"Diagnóstico en Vivo: Schedule C, SE y D ({prof})",
                "summary": summary,
                "bullets": bullets,
                "source": f"Cálculo en vivo RAM ({yr}) + Instrucciones IRS Schedules C, SE y D",
                "action": {"tab": "income", "label": "Ir a Ingresos y Schedule C"},
                "followups": ["¿Cómo funcionan los pagos estimados (1040-ES)?", "Explica mi reembolso o saldo en este perfil"],
                "live_diagnostic": True,
            }
        summary = f"Business (Schedule C) net profit: **{_fmt_money(sc.line_31_net_profit_or_loss)}** | SE Tax (Schedule SE): **{_fmt_money(sse.line_12_total_se_tax)}** | QBI Deduction (Line 13b): **{_fmt_money(calc.line_13b_qbi_deduction)}**."
        bullets = [
            f"Schedule C gross income: {_fmt_money(sc.line_7_gross_income)} | Total expenses: {_fmt_money(sc.line_28_total_expenses)}.",
            f"Automatic 50% SE tax adjustment (Schedule 1): {_fmt_money(sse.line_13_half_deduction)}.",
            f"Net Capital Gain/Loss (Schedule D / Line 7a): {_fmt_money(calc.line_7a_cap_gain_or_loss)} (combined Line 16: {_fmt_money(sd.line_16_combined)}).",
        ]
        return {
            "topic_id": "self_employment_sch_c_se",
            "title": f"Live Diagnostic: Schedule C, SE & D ({prof})",
            "summary": summary,
            "bullets": bullets,
            "source": f"Live RAM Calculation ({yr}) + IRS Schedules C, SE & D Instructions",
            "action": {"tab": "income", "label": "Open Income & Schedule C"},
            "followups": ["How do quarterly estimated taxes (1040-ES) work?", "Explain my refund or balance due in this profile"],
            "live_diagnostic": True,
        }

    if kind == "pre_export_check":
        bullets: list[str] = []
        for w in calc.warnings:
            msg = w.get("es" if is_es else "en") or ""
            if msg:
                bullets.append(("⚠️ " if is_es else "⚠️ ") + msg)
        has_dd = bool((inp.routing_number or "").strip() and (inp.account_number or "").strip() and (inp.account_type or "").strip() in ("checking", "savings"))
        if calc.line_35a_refund > 0:
            if has_dd:
                bullets.append("Depósito Directo (Líneas 35b–35d): configurado completo (sin mostrar números bancarios por privacidad)." if is_es else "Direct Deposit (Lines 35b–35d): configured (bank numbers hidden for privacy).")
            else:
                bullets.append("Depósito Directo (Líneas 35b–35d): vacío — el IRS emitiría cheque por correo salvo que completes Ruta, Cuenta y tipo." if is_es else "Direct Deposit (Lines 35b–35d): blank — IRS would mail a paper check unless you complete Routing, Account, and type.")
        if vault_docs:
            reviewed = set(inp.reviewed_vault_docs or [])
            unrev = [d for d in vault_docs if d.get("doc_type") not in ("FORM-1040", "TEXTODOCX", "NOTE") and d.get("id") not in reviewed and d.get("original_filename") not in reviewed]
            if unrev:
                bullets.append(f"Tienes {len(unrev)} documento(s) en la Bóveda pendientes de marcar como revisados." if is_es else f"You have {len(unrev)} document(s) in the Vault not yet marked as reviewed.")
        if not bullets:
            bullets.append("No se detectaron alertas automáticas en este perfil. Revisa nombre, SSN, dependientes y firma en Página 2 antes de radicar." if is_es else "No automatic warnings detected on this profile. Double-check names, SSNs, dependents, and Page 2 signature before filing.")
        if is_es:
            return {
                "topic_id": "app_export_filing",
                "title": f"Revisión Previa a Exportar ({prof} — {yr})",
                "summary": f"Resultado actual: {'Reembolso de ' + _fmt_money(calc.line_35a_refund) if calc.line_35a_refund > 0 else 'Saldo a pagar de ' + _fmt_money(calc.line_37_amount_owed) if calc.line_37_amount_owed > 0 else 'Balance $0.00'}. Lista de verificación rápida:",
                "bullets": bullets,
                "source": f"Auditoría en vivo RAM ({yr}) + TaxPrep Local Export Checklist",
                "action": {"tab": "export", "label": "Ir a Exportar"},
                "followups": ["Explica mi reembolso o saldo en este perfil", "¿Cómo hago un respaldo portátil .zip?"],
                "live_diagnostic": True,
            }
        return {
            "topic_id": "app_export_filing",
            "title": f"Pre-Export Readiness Check ({prof} — {yr})",
            "summary": f"Current outcome: {'Estimated Refund of ' + _fmt_money(calc.line_35a_refund) if calc.line_35a_refund > 0 else 'Amount Owed of ' + _fmt_money(calc.line_37_amount_owed) if calc.line_37_amount_owed > 0 else '$0.00 Balance'}. Quick checklist:",
            "bullets": bullets,
            "source": f"Live RAM Audit ({yr}) + TaxPrep Local Export Checklist",
            "action": {"tab": "export", "label": "Open Export Section"},
            "followups": ["Explain my refund or balance due in this profile", "How do I export a portable .zip backup?"],
            "live_diagnostic": True,
        }

    # Default live diagnostic: full Form 1040 summary / refund vs owed
    if is_es:
        if calc.line_35a_refund > 0:
            outcome = f"**Reembolso estimado (Línea 35a): {_fmt_money(calc.line_35a_refund)}** porque tus pagos y créditos ({_fmt_money(calc.line_33_total_payments)}) superan tu impuesto total ({_fmt_money(calc.line_24c_total_tax_with_1062)})."
        elif calc.line_37_amount_owed > 0:
            outcome = f"**Saldo estimado a pagar (Línea 37): {_fmt_money(calc.line_37_amount_owed)}** porque tu impuesto total ({_fmt_money(calc.line_24c_total_tax_with_1062)}) supera tus pagos y créditos ({_fmt_money(calc.line_33_total_payments)})."
        else:
            outcome = f"**Balance neto $0.00**: tu impuesto total ({_fmt_money(calc.line_24c_total_tax_with_1062)}) coincide exactamente con tus pagos y créditos ({_fmt_money(calc.line_33_total_payments)})."
        bullets = [
            f"Perfil ({yr}): {fs_lbl} | Ingreso Total (Línea 9): {_fmt_money(calc.line_9_total_income)} → AGI (Línea 11b): {_fmt_money(calc.line_11b_agi)}.",
            f"Deducciones totales (Línea 14): {_fmt_money(calc.line_14_total_deductions)} ({'Schedule A detallada' if calc.std_ded_detail.is_itemizing else 'Deducción Estándar'}: {_fmt_money(calc.line_12e_deduction)} + Schedule 1-A: {_fmt_money(calc.line_13a_sch1a_deductions)} + Caridad 12f: {_fmt_money(calc.line_12f_non_itemizer_charity)} + QBI 13b: {_fmt_money(calc.line_13b_qbi_deduction)}).",
            f"Ingreso Tributable (Línea 15): {_fmt_money(calc.line_15_taxable_income)} → Impuesto Total (Línea 24a): {_fmt_money(calc.line_24a_total_tax)} (Tasa efectiva: {calc.effective_tax_rate_pct:.2f} %, Tramo marginal: {calc.marginal_tax_bracket_pct:.0f} %).",
            f"Pagos y créditos reembolsables (Línea 33): {_fmt_money(calc.line_33_total_payments)} (Retenciones: {_fmt_money(calc.line_25d_total_withholding)}, Estimados: {_fmt_money(calc.line_26_estimated_payments)}, EIC: {_fmt_money(calc.line_27a_eic)}, ACTC: {_fmt_money(calc.line_28_actc)}).",
        ]
        if calc.warnings:
            first_w = calc.warnings[0].get("es") or ""
            if first_w:
                bullets.append(f"⚠️ Alerta activa: {first_w}")
        return {
            "topic_id": "refund_owed_direct_deposit",
            "title": f"Resumen en Vivo del Form 1040 ({prof} — {yr})",
            "summary": outcome,
            "bullets": bullets,
            "source": f"Cálculo en vivo RAM ({yr}) + Form 1040 Líneas 9–37",
            "action": {"tab": "inspector", "label": "Abrir Resumen 1040"},
            "followups": ["Compara mi Deducción Estándar vs. Schedule A", "Revisa mis deducciones Schedule 1-A en este perfil", "¿Qué debo revisar antes de exportar?"],
            "live_diagnostic": True,
        }

    if calc.line_35a_refund > 0:
        outcome = f"**Estimated Refund (Line 35a): {_fmt_money(calc.line_35a_refund)}** because your payments & refundable credits ({_fmt_money(calc.line_33_total_payments)}) exceed your total tax ({_fmt_money(calc.line_24c_total_tax_with_1062)})."
    elif calc.line_37_amount_owed > 0:
        outcome = f"**Estimated Amount Owed (Line 37): {_fmt_money(calc.line_37_amount_owed)}** because your total tax ({_fmt_money(calc.line_24c_total_tax_with_1062)}) exceeds your payments & credits ({_fmt_money(calc.line_33_total_payments)})."
    else:
        outcome = f"**$0.00 Net Balance**: your total tax ({_fmt_money(calc.line_24c_total_tax_with_1062)}) exactly matches your payments & credits ({_fmt_money(calc.line_33_total_payments)})."
    bullets = [
        f"Profile ({yr}): {fs_lbl} | Total Income (Line 9): {_fmt_money(calc.line_9_total_income)} → AGI (Line 11b): {_fmt_money(calc.line_11b_agi)}.",
        f"Total Deductions (Line 14): {_fmt_money(calc.line_14_total_deductions)} ({'Schedule A Itemized' if calc.std_ded_detail.is_itemizing else 'Standard Deduction'}: {_fmt_money(calc.line_12e_deduction)} + Schedule 1-A: {_fmt_money(calc.line_13a_sch1a_deductions)} + Charity 12f: {_fmt_money(calc.line_12f_non_itemizer_charity)} + QBI 13b: {_fmt_money(calc.line_13b_qbi_deduction)}).",
        f"Taxable Income (Line 15): {_fmt_money(calc.line_15_taxable_income)} → Total Tax (Line 24a): {_fmt_money(calc.line_24a_total_tax)} (Effective rate: {calc.effective_tax_rate_pct:.2f}%, Marginal bracket: {calc.marginal_tax_bracket_pct:.0f}%).",
        f"Total Payments & Refundable Credits (Line 33): {_fmt_money(calc.line_33_total_payments)} (Withholding: {_fmt_money(calc.line_25d_total_withholding)}, Estimated: {_fmt_money(calc.line_26_estimated_payments)}, EIC: {_fmt_money(calc.line_27a_eic)}, ACTC: {_fmt_money(calc.line_28_actc)}).",
    ]
    if calc.warnings:
        first_w = calc.warnings[0].get("en") or ""
        if first_w:
            bullets.append(f"⚠️ Active alert: {first_w}")
    return {
        "topic_id": "refund_owed_direct_deposit",
        "title": f"Live Form 1040 Summary ({prof} — {yr})",
        "summary": outcome,
        "bullets": bullets,
        "source": f"Live RAM Calculation ({yr}) + Form 1040 Lines 9–37",
        "action": {"tab": "inspector", "label": "Open 1040 Summary"},
        "followups": ["Compare my Standard vs. Schedule A deduction", "Check my Schedule 1-A deductions in this profile", "What should I double-check before exporting?"],
        "live_diagnostic": True,
    }


def _build_status_followup_note(
    topic_id: str,
    target_fs: FilingStatus,
    rules: dict[str, Any],
    yr: int,
    is_es: bool,
) -> Optional[str]:
    """Generate a direct, status-specific answer when the user follows up with a filing status."""
    fs_key = target_fs.value
    fs_lbl = _STATUS_LABELS["es" if is_es else "en"][fs_key]
    std_base = rules["standard_deduction"]["base"]
    sa_r = rules["schedule_a"]
    s1a_r = rules["schedule_1a"]
    ch_r = rules["standard_deduction"]["non_itemizer_charity_cap"]
    cred_r = rules["credits"]

    if topic_id == "std_deduction":
        std_val = float(std_base.get(fs_key, std_base["single"]))
        return (
            f"Para **{fs_lbl}** en {yr}, la Deducción Estándar es **{_fmt_money(std_val)}**."
            + (" (En MFS, si un cónyuge detalla en Schedule A, el otro no puede usar Deducción Estándar)." if fs_key == "mfs" else "")
            if is_es
            else f"For **{fs_lbl}** in {yr}, the Standard Deduction is **{_fmt_money(std_val)}**."
            + (" (Under MFS, if one spouse itemizes on Schedule A, the other spouse's Standard Deduction is $0)." if fs_key == "mfs" else "")
        )
    if topic_id == "sch_a_salt":
        bucket = "mfs" if fs_key == "mfs" else "other"
        cap = float(sa_r["salt_base_cap"][bucket])
        po = float(sa_r["salt_phaseout_thresh"][bucket])
        return (
            f"En **{fs_lbl} ({yr})**, el tope de deducción SALT en Schedule A es **{_fmt_money(cap)}** (con reducción gradual a partir de **{_fmt_money(po)}** de MAGI)."
            if is_es
            else f"For **{fs_lbl} ({yr})**, the Schedule A SALT cap is **{_fmt_money(cap)}** (phasing down above **{_fmt_money(po)}** MAGI)."
        )
    if topic_id == "sch1a_tips":
        if fs_key == "mfs":
            return (
                f"**No aplica en {fs_lbl}:** los contribuyentes Casados por Separado (MFS) no son elegibles para la deducción de propinas (Schedule 1-A Parte II)."
                if is_es
                else f"**Not eligible under {fs_lbl}:** Married Filing Separately cannot claim the Qualified Tips deduction (Schedule 1-A Part II)."
            )
        po = float(s1a_r["tips_ot_magi_thresh"]["mfj" if fs_key == "mfj" else "other"])
        cap = float(s1a_r["tips_cap"])
        return (
            f"En **{fs_lbl} ({yr})**, el tope de Propinas Calificadas es **{_fmt_money(cap)}** con reducción por MAGI a partir de **{_fmt_money(po)}**."
            if is_es
            else f"For **{fs_lbl} ({yr})**, the Qualified Tips cap is **{_fmt_money(cap)}** with MAGI phaseout starting at **{_fmt_money(po)}**."
        )
    if topic_id == "sch1a_overtime":
        if fs_key == "mfs":
            return (
                f"**No aplica en {fs_lbl}:** Casado por Separado (MFS) no califica para la deducción de horas extra (Schedule 1-A Parte III)."
                if is_es
                else f"**Not eligible under {fs_lbl}:** Married Filing Separately cannot claim the Qualified Overtime deduction (Schedule 1-A Part III)."
            )
        cap = float(s1a_r["ot_cap"]["mfj" if fs_key == "mfj" else "other"])
        po = float(s1a_r["tips_ot_magi_thresh"]["mfj" if fs_key == "mfj" else "other"])
        return (
            f"En **{fs_lbl} ({yr})**, el tope de Horas Extra Calificadas es **{_fmt_money(cap)}** con reducción por MAGI a partir de **{_fmt_money(po)}**."
            if is_es
            else f"For **{fs_lbl} ({yr})**, the Qualified Overtime cap is **{_fmt_money(cap)}** with MAGI phaseout starting at **{_fmt_money(po)}**."
        )
    if topic_id == "sch1a_car_loan":
        cap = float(s1a_r["car_cap"])
        po = float(s1a_r["car_magi_thresh"]["mfj" if fs_key == "mfj" else "other"])
        return (
            f"En **{fs_lbl} ({yr})**, el interés de préstamo de auto ensamblado en EE. UU. tiene tope de **{_fmt_money(cap)}** con reducción sobre **{_fmt_money(po)}** de MAGI (sí está disponible incluso en MFS)."
            if is_es
            else f"For **{fs_lbl} ({yr})**, U.S.-assembled car loan interest is capped at **{_fmt_money(cap)}** phasing out above **{_fmt_money(po)}** MAGI (available even for MFS)."
        )
    if topic_id == "sch1a_senior":
        if fs_key == "mfs":
            return (
                f"**No aplica en {fs_lbl}:** Casado por Separado (MFS) no califica para el bono adicional de Adulto Mayor 65+ (Schedule 1-A Parte V)."
                if is_es
                else f"**Not eligible under {fs_lbl}:** Married Filing Separately cannot claim the Enhanced Senior 65+ bonus (Schedule 1-A Part V)."
            )
        per_p = float(s1a_r["senior_bonus_per_person"])
        po = float(s1a_r["senior_magi_thresh"]["mfj" if fs_key == "mfj" else "other"])
        max_amt = per_p * 2 if fs_key == "mfj" else per_p
        return (
            f"En **{fs_lbl} ({yr})**, el bono Senior 65+ es de **{_fmt_money(per_p)}** por persona elegible (hasta **{_fmt_money(max_amt)}**) con reducción sobre **{_fmt_money(po)}** de MAGI."
            if is_es
            else f"For **{fs_lbl} ({yr})**, the Senior 65+ bonus is **{_fmt_money(per_p)}** per eligible spouse (up to **{_fmt_money(max_amt)}**) phasing out above **{_fmt_money(po)}** MAGI."
        )
    if topic_id == "non_itemizer_charity":
        cap = float(ch_r["mfj"] if fs_key == "mfj" else ch_r["other"])
        return (
            f"En **{fs_lbl} ({yr})**, la deducción de donativos en efectivo para no detallantes (Línea 12f) tiene un tope de **{_fmt_money(cap)}**."
            if is_es
            else f"For **{fs_lbl} ({yr})**, the Line 12f non-itemizer cash charity deduction cap is **{_fmt_money(cap)}**."
        )
    if topic_id == "eic":
        if fs_key == "mfs":
            return (
                f"En **{fs_lbl}**, generalmente **no calificas para EIC**, salvo que cumplas la excepción especial de cónyuges separados viviendo aparte los últimos 6 meses del año con un hijo calificado."
                if is_es
                else f"Under **{fs_lbl}**, you are generally **ineligible for EIC** unless you meet the special separated-spouse rule (lived apart the last 6 months of the year with a qualifying child)."
            )
        return (
            f"En **{fs_lbl} ({yr})**, puedes reclamar EIC si tu ingreso ganado y AGI están dentro de los límites según el número de hijos calificados y tus inversiones no superan **{_fmt_money(rules['eic']['investment_limit'])}**."
            if is_es
            else f"Under **{fs_lbl} ({yr})**, you can claim EIC if earned income and AGI stay within the child-count limits and investment income does not exceed **{_fmt_money(rules['eic']['investment_limit'])}**."
        )
    if topic_id == "ctc_actc_8812":
        po = float(cred_r["ctc_phaseout_threshold"]["mfj" if fs_key == "mfj" else "other"])
        return (
            f"En **{fs_lbl} ({yr})**, la reducción del Crédito Tributario por Hijos (Schedule 8812) comienza sobre **{_fmt_money(po)}** de MAGI ($50 menos por cada $1,000 o fracción de exceso)."
            if is_es
            else f"For **{fs_lbl} ({yr})**, Child Tax Credit phaseout starts above **{_fmt_money(po)}** MAGI ($50 reduction per $1,000 or fraction over)."
        )
    return None


def _build_profile_note(
    topic_id: str,
    active_input: Optional[TaxReturnInput],
    active_calc: Optional[Form1040Result],
    rules: dict[str, Any],
    is_es: bool,
) -> str:
    """Build a crisp, zero-PII 1-line live RAM note tailoring a KB answer to the active profile."""
    if active_input is None or active_calc is None:
        return ""
    yr = int(active_input.tax_year or 2026)
    fs_key = active_input.filing_status.value
    fs_lbl = _STATUS_LABELS["es" if is_es else "en"].get(fs_key, fs_key.upper())
    c = active_calc

    if topic_id == "std_deduction":
        used = (
            ("Schedule A detallada" if c.std_ded_detail.is_itemizing else "Deducción Estándar")
            if is_es
            else ("Schedule A Itemized" if c.std_ded_detail.is_itemizing else "Standard Deduction")
        )
        return (
            f"En tu perfil ({fs_lbl} • {yr}): tu Deducción Estándar es **{_fmt_money(c.std_ded_detail.standard_deduction)}** vs. Schedule A **{_fmt_money(c.schedule_a.line_18_total_itemized)}** → actualmente aplicando **{used}**."
            if is_es
            else f"In your open profile ({fs_lbl} • {yr}): Standard Deduction is **{_fmt_money(c.std_ded_detail.standard_deduction)}** vs. Schedule A **{_fmt_money(c.schedule_a.line_18_total_itemized)}** → currently applying **{used}**."
        )
    if topic_id == "sch_a_salt":
        sa = c.schedule_a
        return (
            f"En tu perfil ({fs_lbl} • {yr}): tu tope SALT aplicable es **{_fmt_money(sa.salt_effective_cap)}**; llevas **{_fmt_money(sa.line_5e_salt_limited)}** en Línea 5e."
            if is_es
            else f"In your open profile ({fs_lbl} • {yr}): your effective SALT cap is **{_fmt_money(sa.salt_effective_cap)}**; currently **{_fmt_money(sa.line_5e_salt_limited)}** on Line 5e."
        )
    if topic_id == "sch_a_mortgage":
        n_m = len(active_input.form_1098_mortgages or [])
        return (
            f"En tu perfil: tienes **{n_m}** Form 1098 registrado(s) con **{_fmt_money(c.schedule_a.line_8a_form_1098_interest_points)}** en intereses hipotecarios (Línea 8a)."
            if is_es
            else f"In your open profile: **{n_m}** Form 1098 entry(ies) entered with **{_fmt_money(c.schedule_a.line_8a_form_1098_interest_points)}** in mortgage interest (Line 8a)."
        )
    if topic_id == "non_itemizer_charity":
        cap = float(rules["standard_deduction"]["non_itemizer_charity_cap"]["mfj" if fs_key == "mfj" else "other"])
        return (
            f"En tu perfil ({fs_lbl}): tu tope Línea 12f es **{_fmt_money(cap)}**; actualmente aplicado **{_fmt_money(c.line_12f_non_itemizer_charity)}**."
            if is_es
            else f"In your open profile ({fs_lbl}): your Line 12f cap is **{_fmt_money(cap)}**; currently applied **{_fmt_money(c.line_12f_non_itemizer_charity)}**."
        )
    if topic_id in ("sch1a_tips", "sch1a_overtime", "sch1a_car_loan", "sch1a_senior"):
        s1a = c.schedule_1a
        mfs_warn = (
            " (Nota: MFS solo permite Interés de Auto Parte IV)"
            if (fs_key == "mfs" and is_es)
            else " (Note: MFS only allows Car Loan Interest Part IV)"
            if fs_key == "mfs"
            else ""
        )
        return (
            f"En tu perfil ({fs_lbl} • AGI {_fmt_money(c.line_11b_agi)}): tu deducción total de Schedule 1-A es **{_fmt_money(s1a.line_44_total_additional_deductions)}**{mfs_warn}."
            if is_es
            else f"In your open profile ({fs_lbl} • AGI {_fmt_money(c.line_11b_agi)}): total Schedule 1-A deduction is **{_fmt_money(s1a.line_44_total_additional_deductions)}**{mfs_warn}."
        )
    if topic_id == "eic":
        ed = c.eic_detail
        return (
            f"En tu perfil ({fs_lbl}): EIC actual **{_fmt_money(c.line_27a_eic)}** con **{getattr(ed, 'qualifying_children_count', 0)}** hijo(s) calificado(s) y AGI de {_fmt_money(c.line_11b_agi)}."
            if is_es
            else f"In your open profile ({fs_lbl}): current EIC is **{_fmt_money(c.line_27a_eic)}** with **{getattr(ed, 'qualifying_children_count', 0)}** qualifying child(ren) at AGI {_fmt_money(c.line_11b_agi)}."
        )
    if topic_id in ("ctc_actc_8812", "dependents_rules"):
        n_dep = len(c.dependent_summary or [])
        tot = c.line_19_ctc_odc + c.line_28_actc
        return (
            f"En tu perfil: **{n_dep}** dependiente(s) registrado(s) → CTC/ODC + ACTC actual: **{_fmt_money(tot)}**."
            if is_es
            else f"In your open profile: **{n_dep}** dependent(s) entered → current CTC/ODC + ACTC: **{_fmt_money(tot)}**."
        )
    if topic_id == "tax_brackets":
        return (
            f"En tu perfil ({fs_lbl}): Ingreso Tributable **{_fmt_money(c.line_15_taxable_income)}** → tramo marginal **{c.marginal_tax_bracket_pct:.0f} %**, tasa efectiva **{c.effective_tax_rate_pct:.2f} %**."
            if is_es
            else f"In your open profile ({fs_lbl}): Taxable Income **{_fmt_money(c.line_15_taxable_income)}** → **{c.marginal_tax_bracket_pct:.0f}%** marginal bracket, **{c.effective_tax_rate_pct:.2f}%** effective rate."
        )
    if topic_id in ("self_employment_sch_c_se", "qbi_199a"):
        return (
            f"En tu perfil: ganancia neta Schedule C **{_fmt_money(c.schedule_c.line_31_net_profit_or_loss)}** | Impuesto SE **{_fmt_money(c.schedule_se.line_12_total_se_tax)}** | QBI **{_fmt_money(c.line_13b_qbi_deduction)}**."
            if is_es
            else f"In your open profile: Schedule C net profit **{_fmt_money(c.schedule_c.line_31_net_profit_or_loss)}** | SE Tax **{_fmt_money(c.schedule_se.line_12_total_se_tax)}** | QBI **{_fmt_money(c.line_13b_qbi_deduction)}**."
        )
    if topic_id == "form_8962_aca":
        f89 = c.form_8962
        if f89.has_1095a:
            return (
                f"En tu perfil: Form 8962 activo al **{f89.line_5_fpl_pct} % FPL** (Crédito neto: {_fmt_money(f89.line_26_net_ptc_to_sch3_9)} | Devolución: {_fmt_money(f89.line_27_excess_aptc_to_sch2_1a)})."
                if is_es
                else f"In your open profile: Form 8962 active at **{f89.line_5_fpl_pct}% FPL** (Net PTC: {_fmt_money(f89.line_26_net_ptc_to_sch3_9)} | Repayment: {_fmt_money(f89.line_27_excess_aptc_to_sch2_1a)})."
            )
        return (
            "En tu perfil: aún no hay ningún Form 1095-A registrado."
            if is_es
            else "In your open profile: no Form 1095-A is entered yet."
        )
    if topic_id == "refund_owed_direct_deposit":
        if c.line_35a_refund > 0:
            return (
                f"En tu perfil ({yr}): reembolso estimado actual de **{_fmt_money(c.line_35a_refund)}**."
                if is_es
                else f"In your open profile ({yr}): current estimated refund is **{_fmt_money(c.line_35a_refund)}**."
            )
        if c.line_37_amount_owed > 0:
            return (
                f"En tu perfil ({yr}): saldo estimado a pagar actual de **{_fmt_money(c.line_37_amount_owed)}**."
                if is_es
                else f"In your open profile ({yr}): current estimated amount owed is **{_fmt_money(c.line_37_amount_owed)}**."
            )
    return ""


def _inject_contextual_sim_chip(
    resp: dict[str, Any],
    topic_id: str,
    active_input: Optional[TaxReturnInput],
    is_es: bool,
) -> None:
    """Append one smart 'What-If' simulation chip tailored to the current topic."""
    sim_chips_es = {
        "std_deduction": "¿Qué pasa si agrego $18,000 de hipoteca?",
        "sch_a_mortgage": "¿Qué pasa si agrego $15,000 de hipoteca?",
        "sch_a_salt": "¿Qué pasa si cambio a Casado en Conjunto (MFJ)?",
        "non_itemizer_charity": "¿Qué pasa si dono $1,000 a caridad?",
        "tax_brackets": "¿Qué pasa si gano $5,000 más?",
        "w2_boxes": "¿Qué pasa si gano $5,000 más?",
        "ctc_actc_8812": "¿Qué pasa si agrego 1 hijo?",
        "dependents_rules": "¿Qué pasa si agrego 1 hijo?",
        "eic": "¿Qué pasa si agrego 1 hijo?",
        "schedule_1_adjustments": "¿Cuánto ahorro si aporto $3,000 a una IRA tradicional?",
        "retirement_1099r_ira": "¿Cuánto ahorro si aporto $3,000 a una IRA tradicional?",
        "self_employment_sch_c_se": "¿Qué pasa si recibo $10,000 en 1099-NEC?",
        "sch1a_tips": "¿Qué pasa si tengo $8,000 en propinas calificadas?",
        "sch1a_overtime": "¿Qué pasa si tengo $6,000 en horas extra?",
        "filing_statuses": "¿Qué pasa si cambio a Cabeza de Familia (HOH)?",
    }
    sim_chips_en = {
        "std_deduction": "What if I add $18,000 in mortgage interest?",
        "sch_a_mortgage": "What if I add $15,000 in mortgage interest?",
        "sch_a_salt": "What if I switch to Married Filing Jointly (MFJ)?",
        "non_itemizer_charity": "What if I donate $1,000 to charity?",
        "tax_brackets": "What if I earn $5,000 more?",
        "w2_boxes": "What if I earn $5,000 more?",
        "ctc_actc_8812": "What if I add 1 child?",
        "dependents_rules": "What if I add 1 child?",
        "eic": "What if I add 1 child?",
        "schedule_1_adjustments": "How much would I save if I contribute $3,000 to a Traditional IRA?",
        "retirement_1099r_ira": "How much would I save if I contribute $3,000 to a Traditional IRA?",
        "self_employment_sch_c_se": "What if I add $10,000 in 1099-NEC income?",
        "sch1a_tips": "What if I have $8,000 in qualified tips?",
        "sch1a_overtime": "What if I have $6,000 in qualified overtime?",
        "filing_statuses": "What if I switch to Head of Household (HOH)?",
    }
    chip = (sim_chips_es if is_es else sim_chips_en).get(topic_id)
    if not chip:
        return
    # Avoid suggesting switching to the filing status already active
    if active_input is not None and topic_id == "sch_a_salt" and active_input.filing_status == FilingStatus.MFJ:
        chip = "¿Qué pasa si cambio a Casado por Separado (MFS)?" if is_es else "What if I switch to Married Filing Separately (MFS)?"
    elif active_input is not None and topic_id == "filing_statuses" and active_input.filing_status == FilingStatus.HOH:
        chip = "¿Qué pasa si cambio a Soltero (Single)?" if is_es else "What if I switch to Single?"
    fups = list(resp.get("followups") or [])
    if chip not in fups:
        fups = (fups[:2] + [chip])[:4]
        resp["followups"] = fups


_COMPOUND_VERDICTS: dict[frozenset[str], tuple[str, str]] = {
    frozenset({"ctc_actc_8812", "eic"}): (
        "**Yes — they are fully compatible and stack together.** A qualifying child can generally count for both the Child Tax Credit (Schedule 8812) and the Earned Income Credit (Line 27a) if all IRS age, residency, SSN, and income rules are met.",
        "**Sí — son totalmente compatibles y se suman juntos.** Un mismo hijo calificado puede contar tanto para el Crédito Tributario por Hijos (Schedule 8812) como para el EIC (Línea 27a) si cumple los requisitos del IRS de edad, residencia, SSN e ingreso.",
    ),
    frozenset({"std_deduction", "sch_a_mortgage"}): (
        "**They are mutually exclusive — you take the larger of the two.** Mortgage interest (Form 1098) only lowers your tax if your total Schedule A itemized deductions beat your Standard Deduction.",
        "**Son excluyentes — se aplica la mayor de las dos.** Los intereses hipotecarios (Form 1098) solo reducen tu impuesto si la suma total de tu Schedule A supera tu Deducción Estándar.",
    ),
    frozenset({"std_deduction", "sch_a_salt"}): (
        "**They are mutually exclusive — SALT only helps if you itemize on Schedule A.** TaxPrep automatically compares your Standard Deduction vs. Schedule A (including capped SALT) and picks whichever saves more tax.",
        "**Son excluyentes — SALT solo aplica si detallas en Schedule A.** TaxPrep compara automáticamente tu Deducción Estándar contra tu Schedule A (incluyendo el tope SALT) y elige la que más te ahorre.",
    ),
    frozenset({"std_deduction", "non_itemizer_charity"}): (
        "**Yes — they stack in 2026+.** Even if you take the Standard Deduction (Line 12e), you can ALSO deduct qualifying cash charitable donations on Line 12f (up to $1,000 Single / $2,000 MFJ).",
        "**Sí — se acumulan en 2026+.** Aunque uses la Deducción Estándar (Línea 12e), TAMBIÉN puedes deducir donativos en efectivo calificados en la Línea 12f (hasta $1,000 Soltero / $2,000 MFJ).",
    ),
    frozenset({"sch1a_tips", "sch1a_overtime"}): (
        "**Yes — both can be claimed together on Schedule 1-A** (Parts II and III) on top of your Standard or Itemized deduction, each with its own cap and MAGI phaseout (MFS is excluded from both).",
        "**Sí — ambas se pueden reclamar juntas en el Schedule 1-A** (Partes II y III) además de tu Deducción Estándar o Schedule A, cada una con su propio tope y reducción por MAGI (MFS no califica).",
    ),
    frozenset({"self_employment_sch_c_se", "qbi_199a"}): (
        "**Yes — they work together on Schedule C business profit.** Your net Schedule C profit triggers Schedule SE tax (with a 50% adjustment) AND can qualify for up to a 20% QBI deduction (Form 8995 / Line 13b).",
        "**Sí — trabajan juntos sobre la ganancia de Schedule C.** Tu ganancia neta de Schedule C calcula el impuesto SE (con ajuste del 50 %) Y además puede calificar para hasta un 20 % de deducción QBI (Form 8995 / Línea 13b).",
    ),
    frozenset({"home_office_deduction", "self_employment_sch_c_se"}): (
        "**Yes — Home Office (Form 8829) reduces Schedule C net profit** (lowering both income tax and 15.3% SE tax), provided the space is used exclusively and regularly for your self-employment business (not W-2 employment).",
        "**Sí — Oficina en Casa (Form 8829) reduce la ganancia neta de Schedule C** (bajando tanto el impuesto sobre ingreso como el 15.3 % de SE), siempre que el espacio sea de uso exclusivo y regular para tu negocio independiente (no para empleo W-2).",
    ),
}


def _try_synthesize_compound_answer(
    norm_q: str,
    hits: list[tuple[str, float]],
    idx: _AssistantIndex,
    is_es: bool,
    meta: dict[str, Any],
    active_input: Optional[TaxReturnInput],
    active_calc: Optional[Form1040Result],
    rules: dict[str, Any],
) -> Optional[dict[str, Any]]:
    """Combine two strongly-matched topics when the user asks a compound/comparison question."""
    if len(hits) < 2:
        return None
    has_cue = bool(_COMPOUND_CUE_RE.search(norm_q)) or (
        bool(re.search(r"\b(y|and)\b", norm_q)) and len(norm_q.split()) >= 6
    )
    if not has_cue:
        return None

    id1, sc1 = hits[0]
    id2, sc2 = hits[1]
    # Prefer an explicitly curated compound pair among top-3 hits (e.g. CTC + EIC over CTC + Dependents)
    if len(hits) >= 3 and frozenset({id1, id2}) not in _COMPOUND_VERDICTS:
        for cand_id, cand_sc in hits[1:]:
            if cand_id != id1 and cand_sc >= 4.5 and frozenset({id1, cand_id}) in _COMPOUND_VERDICTS:
                id2, sc2 = cand_id, cand_sc
                break
    if id1 == id2 or sc1 < 4.5 or sc2 < 4.5 or sc2 < sc1 * 0.45:
        return None
    # Skip if primary topic is already a dedicated comparison topic
    if id1 in ("flsa_w2_vs_1099_classification", "residency_immigration_1040_vs_1040nr", "legal_ages_minor_vs_irs"):
        return None

    e1 = idx.entries[id1]
    e2 = idx.entries[id2]
    t1 = re.sub(r"\s*\([^)]*\)\s*$", "", e1["title_es" if is_es else "title_en"]).strip()
    t2 = re.sub(r"\s*\([^)]*\)\s*$", "", e2["title_es" if is_es else "title_en"]).strip()
    pair_key = frozenset({id1, id2})

    if pair_key in _COMPOUND_VERDICTS:
        verdict = _COMPOUND_VERDICTS[pair_key][1 if is_es else 0]
        summary = verdict
    else:
        s1 = e1["summary_es" if is_es else "summary_en"]
        s2 = e2["summary_es" if is_es else "summary_en"]
        summary = f"**{t1}:** {s1}\n\n**{t2}:** {s2}"

    d1 = e1["details_es" if is_es else "details_en"][:2]
    d2 = e2["details_es" if is_es else "details_en"][:2]
    bullets = [f"**{t1}:** {b}" for b in d1] + [f"**{t2}:** {b}" for b in d2]

    act_out = None
    if e1.get("action"):
        act = e1["action"]
        act_out = {k: v for k, v in act.items() if k not in ("label_en", "label_es")}
        act_out["label"] = act.get("label_es" if is_es else "label_en") or ""

    src1 = e1["source_es" if is_es else "source_en"]
    src2 = e2["source_es" if is_es else "source_en"]
    fups = []
    for q in (e1["followups_es" if is_es else "followups_en"][:2] + e2["followups_es" if is_es else "followups_en"][:2]):
        if q not in fups:
            fups.append(q)

    resp: dict[str, Any] = {
        "ok": True,
        "topic_id": id1,
        "title": f"{t1} + {t2}",
        "summary": summary,
        "bullets": bullets,
        "source": f"{src1} · {src2}",
        "action": act_out,
        "followups": fups[:4],
        "live_diagnostic": False,
        "is_compound": True,
        "meta": meta,
    }
    pnote = _build_profile_note(id1, active_input, active_calc, rules, is_es)
    if pnote:
        resp["profile_note"] = pnote
    _inject_contextual_sim_chip(resp, id1, active_input, is_es)
    return resp


def ask_tax_assistant(
    question: str,
    *,
    lang: str = "en",
    tax_year: int = 2026,
    active_input: Optional[TaxReturnInput] = None,
    active_calc: Optional[Form1040Result] = None,
    vault_docs: Optional[list[dict[str, Any]]] = None,
    history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Answer an IRS Federal 1040, live profile, simulation, or TaxPrep Local question 100% offline."""
    q_raw = str(question or "").strip()
    is_es = str(lang or "en").lower().startswith("es")
    yr = int((active_input.tax_year if active_input else tax_year) or 2026)
    rules = get_tax_rules(yr)
    meta = get_assistant_meta(yr, lang)

    if not q_raw:
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": "Asistente IA Local de TaxPrep" if is_es else "TaxPrep Local AI Assistant",
            "summary": (
                f"Pregúntame sobre el Form 1040 ({yr}), reglas del IRS, tus cálculos actuales en RAM o simula escenarios como *'¿Qué pasa si gano $5,000 más?'*."
                if is_es
                else f"Ask me about {yr} Form 1040, IRS rules, your live RAM calculations, or simulate scenarios like *'What if I earn $5,000 more?'*."
            ),
            "bullets": [],
            "source": f"TaxPrep Local Offline AI ({yr})",
            "action": None,
            "followups": get_assistant_suggestions(yr, lang),
            "live_diagnostic": False,
            "meta": meta,
        }

    norm_q = _normalize(q_raw)

    # 1) Friendly greetings, curiosity ("¿cómo estás?", "¿cómo me ayudas a llenar la 1040?"), & thanks/bye
    if _GREETING_RE.match(norm_q):
        is_how_are_you = bool(re.search(r"\b(como estas|como te va|que tal|todo bien|como andas|how are you|how'?s it going|what'?s up)\b", norm_q))
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": (
                "¡Hola! Todo muy bien por aquí" if (is_es and is_how_are_you)
                else "¡Hola! Soy TaxPrep IA" if is_es
                else "Hi! Doing great and ready to help" if is_how_are_you
                else "Hi! I'm TaxPrep AI"
            ),
            "summary": (
                f"¡Hola! Estoy muy bien y aquí a tu disposición **100 % offline** para ayudarte a llenar tu **Form 1040 ({yr})** paso a paso. **¿Quieres que te guíe desde el principio?** Cuéntame qué has llenado hasta ahora, con qué estado civil vas a declarar o qué documentos tienes a la mano — y en cualquier momento, si tienes duda con una pregunta, un encasillado para marcar o el significado de alguna palabra en la aplicación, **no dudes en preguntarme**."
                if is_es
                else f"Hi! I'm doing great and right here **100% offline** to help you complete your **{yr} Form 1040** step by step. **Would you like me to guide you from the start?** Tell me what you've filled out so far, your filing status, or which documents you have handy—and anytime you have a doubt about a question, a checkbox, or any term in the app, **please don't hesitate to ask**."
            ),
            "bullets": (
                [
                    "**Guía paso a paso en vivo:** dime *'Es mi primera vez, guíame'* o cuéntame qué documentos tienes (*'Tengo mi W-2 y mi 1098, soy Soltero'*) y armo tu ruta exacta.",
                    "**Tus cálculos y ahorro en RAM:** pregúntame *'Explica mi reembolso'*, *'¿Cómo puedo bajar mis impuestos legalmente?'* o *'¿Qué debo revisar antes de exportar?'*.",
                    "**Simulaciones y dudas del IRS:** prueba escenarios (*'¿Qué pasa si gano $5,000 más?'*) o pregunta por cualquier formulario/casilla (W-2, 1099, 1098, Schedule 1-A, SALT, EIC, CTC/8812).",
                ]
                if is_es
                else [
                    "**Live step-by-step coaching:** say *'It's my first time, guide me'* or tell me what forms you have (*'I have my W-2 and 1098, filing Single'*) and I'll map your exact steps.",
                    "**Live RAM diagnostics & savings:** ask *'Explain my refund'*, *'How can I legally lower my taxes?'*, or *'What should I double-check before exporting?'*.",
                    "**Simulations & IRS rules:** run *'What if…?'* scenarios or ask about any box/form (W-2, 1099, 1098, Schedule 1-A, SALT, EIC, CTC/8812).",
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr})",
            "action": None,
            "followups": (
                [
                    "Es mi primera vez, guíame paso a paso",
                    "Explica mi reembolso o saldo en este perfil",
                    "¿Cómo puedo bajar mis impuestos legalmente?",
                    f"¿Cuál es la Deducción Estándar y el límite SALT en {yr}?",
                ]
                if is_es
                else [
                    "It's my first time, guide me step by step",
                    "Explain my refund or balance due in this profile",
                    "How can I legally lower my taxes?",
                    f"What are the {yr} Standard Deduction and SALT caps?",
                ]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    if _THANKS_BYE_RE.match(norm_q):
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": "¡Con mucho gusto!" if is_es else "You're very welcome!",
            "summary": (
                f"Cuando tengas otra duda sobre el **Form 1040 ({yr})**, tus formularios W-2/1099/1098 o quieras simular un escenario en RAM, solo escríbeme aquí. ¡Éxito con tu declaración!"
                if is_es
                else f"Whenever you have another question about **{yr} Form 1040**, your W-2/1099/1098 forms, or want to run a RAM simulation, just ask here. Best of luck with your return!"
            ),
            "bullets": [],
            "source": f"TaxPrep Local Offline AI ({yr})",
            "action": None,
            "followups": (
                ["¿Qué debo revisar antes de exportar?", "Explica mi reembolso o saldo en este perfil"]
                if is_es
                else ["What should I double-check before exporting?", "Explain my refund or balance due in this profile"]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    if _WHAT_CAN_I_ASK_RE.search(norm_q):
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": (
                f"¿Qué puedes preguntarle a TaxPrep IA? ({yr})"
                if is_es
                else f"What Can You Ask TaxPrep AI? ({yr})"
            ),
            "summary": (
                "Domino **4 áreas clave** 100 % offline en tu computadora (enfocadas en el Form 1040 federal y el uso de TaxPrep Local):"
                if is_es
                else "I cover **4 core areas** 100% offline on your PC (focused on Federal Form 1040 and using TaxPrep Local):"
            ),
            "bullets": (
                [
                    "**1. Diccionario IRS y de la app (109 términos y casillas):** pregúntame *'¿Qué es el IRS?'*, *'¿Qué significa P.O. Box?'*, *'¿Qué significa Discap. perm. (4b)?'*, *'¿Qué es Plan de Retiro Laboral?'*, *'¿Qué es la Bóveda de Documentos?'* o *'¿Qué es el Visor PDF y cómo se usa?'*.",
                    "**2. Tus cálculos en vivo (en RAM, sin mostrar SSN):** *'Explica mi reembolso o saldo'*, *'Compara mi Deducción Estándar vs. Schedule A'* o *'¿Por qué califiqué o no para EIC?'*.",
                    "**3. Simulaciones '¿Qué pasa si…?':** *'¿Qué pasa si gano $5,000 más?'*, *'¿Cuánto ahorro si aporto $3,000 a una IRA?'* o *'¿Y si agrego 1 hijo?'*.",
                    "**4. Guías y reglas oficiales del IRS:** *'¿Cuáles documentos necesito?'*, *'¿Cómo uso la aplicación?'*, *'¿Cuál es la tarifa de millaje en 2026?'* o *'Explica prórroga Form 4868 y plan de pagos Form 9465'*.",
                ]
                if is_es
                else [
                    "**1. IRS & App Glossary (109 terms & checkboxes):** ask *'What is the IRS?'*, *'What does P.O. Box mean?'*, *'What does Perm. disabled (4b) mean?'*, *'What is Workplace Retirement Plan?'*, *'What is the Document Vault?'*, or *'What is the PDF Viewer and how do I use it?'*.",
                    "**2. Live Profile Diagnostics (RAM-only, zero SSNs):** *'Explain my refund or balance due'*, *'Compare my Standard vs. Schedule A deduction'*, or *'Why did or didn't I qualify for EIC?'*.",
                    "**3. 'What if…?' Simulations:** *'What if I earn $5,000 more?'*, *'How much would I save contributing $3,000 to an IRA?'*, or *'What if I add 1 child?'*.",
                    "**4. IRS Rules & App Guides:** *'Which documents do I need?'*, *'How do I use this app?'*, *'What is the 2026 IRS standard mileage rate?'*, or *'Explain Form 4868 extension & Form 9465 payment plan'*.",
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr}) — Guía de Capacidades" if is_es else f"TaxPrep Local Offline AI ({yr}) — Capabilities Guide",
            "action": {"modal": "guide", "label": "Abrir Guía Paso a Paso" if is_es else "Open Step-by-Step Guide"},
            "followups": (
                [
                    "¿Qué es el IRS?",
                    "¿Cuáles documentos necesito?",
                    "Explica mi reembolso o saldo en este perfil",
                ]
                if is_es
                else [
                    "What is the IRS?",
                    "Which documents do I need?",
                    "Explain my refund or balance due in this profile",
                ]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    if _HOW_TO_USE_APP_RE.search(norm_q):
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": (
                f"Cómo usar TaxPrep Local paso a paso ({yr})"
                if is_es
                else f"How to Use TaxPrep Local Step by Step ({yr})"
            ),
            "summary": (
                "Sigue el menú de la barra izquierda de arriba hacia abajo (o el botón **Siguiente Paso →** al final de cada pantalla). Todo se guarda cifrado **100 % en tu computadora** con AES-256-GCM:"
                if is_es
                else "Follow the left sidebar from top to bottom (or click **Next Step →** at the bottom of each screen). Everything stays **100% encrypted locally on your PC** with AES-256-GCM:"
            ),
            "bullets": (
                [
                    "**1. Perfil (arriba izquierda):** pulsa `+ Nuevo perfil` (o elige uno existente), selecciona el Año Fiscal y tu Estado Civil.",
                    "**2. Datos Personales y Dependientes:** ingresa nombre, apellidos, SSN (oculto con el botón Mostrar/Ocultar), fecha de nacimiento, dirección y dependientes.",
                    "**3. Documentos (Bóveda — opcional):** pulsa `+ Adjuntar PDF` para guardar tus W-2, 1099, 1098 o 1095-A; las 20 formas compatibles se autodetectan y puedes abrirlas lado a lado al pasar a Ingresos.",
                    "**4. Ingresos, Schedule 1/1-A y Deducciones:** llena tus W-2, 1098, 1095-A, 1099 y gastos; la app compara automáticamente Deducción Estándar vs. Schedule A y calcula tu reembolso en vivo arriba.",
                    "**5. PDFs Oficiales del IRS y Resumen 1040:** verifica los 6 puntos de la Lista Pre-Exportación (incluido el **Resumen Línea por Línea 1040**) y pulsa **Guardar Paquete Completo** o **Ver Paquete Completo** (o despliega Formularios Individuales para ver/guardar cualquiera por separado).",
                    "**6. Herramientas (arriba derecha):** abre el **Planificador W-4, 1040-ES y Prórrogas (4868/9465)**, Calculadora, Sumadora de Millas 2026, Validador en RAM, Bloc de Notas o TextoDocx. Si tienes duda con cualquier campo (ej. *Titular*, *EIN*, *PMI*), pregúntame aquí.",
                ]
                if is_es
                else [
                    "**1. Return Profile (top-left):** click `+ New Profile` (or select an existing one), set the Tax Year, and pick your Filing Status.",
                    "**2. Personal & Dependents:** enter names, SSN (masked with the Show/Hide toggle), date of birth, address, and dependents.",
                    "**3. Documents (Vault — optional):** click `+ Attach PDF` for your W-2, 1099, 1098, or 1095-A PDFs—all 20 supported forms auto-detect and open side-by-side when entering Income.",
                    "**4. Income, Schedule 1/1-A & Deductions:** enter W-2, 1098, 1095-A, 1099, and expenses; TaxPrep auto-compares Standard vs. Schedule A and updates your live refund/balance in the top bar.",
                    "**5. Official IRS PDFs & 1040 Summary:** verify the 6-item Pre-Export Checklist (including the **Line-by-Line Form 1040 Summary**) and click **Save Complete Packet** or **View Complete Packet** (or expand Individual IRS Forms to preview/save any form separately).",
                    "**6. Tools (top right):** open the **W-4, 1040-ES & Extensions Planner (4868/9465)**, Calculator, 2026 Mileage Adder, RAM Validator, Notes, or TextoDocx. Ask me anytime about any field (e.g., *Owner*, *EIN*, *PMI*).",
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr}) — Guía Rápida" if is_es else f"TaxPrep Local Offline AI ({yr}) — Quick Guide",
            "action": {"modal": "guide", "label": "Abrir Guía Paso a Paso" if is_es else "Open Step-by-Step Guide"},
            "followups": (
                [
                    "¿Qué es un titular?",
                    "¿Qué es el EIN del empleador?",
                    "¿Qué es la W-2?",
                    "¿Qué debo revisar antes de exportar?",
                ]
                if is_es
                else [
                    "What is Owner (Taxpayer/Spouse)?",
                    "What is an Employer EIN?",
                    "What is Form W-2?",
                    "What should I double-check before exporting?",
                ]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    # 1.25) Dedicated direct handlers for the 4 key user-trust & missing-W2 questions
    if _APP_SECURITY_RE.search(norm_q):
        idx = _get_index(yr)
        return _format_kb_response(idx.entries["app_security_safety"], is_es, meta)

    if _APP_INTERNET_RE.search(norm_q):
        idx = _get_index(yr)
        return _format_kb_response(idx.entries["app_internet_offline"], is_es, meta)

    if _AI_MODEL_IDENTITY_RE.search(norm_q):
        idx = _get_index(yr)
        return _format_kb_response(idx.entries["ai_model_identity"], is_es, meta)

    if _MISSING_W2_RE.search(norm_q):
        idx = _get_index(yr)
        return _format_kb_response(idx.entries["missing_w2_form_4852"], is_es, meta)

    math_resp = _try_handle_basic_math(q_raw, norm_q, yr, is_es, meta)
    if math_resp is not None:
        return math_resp

    # Peek at the immediately preceding assistant topic so replies to our Guided Coach questions continue naturally
    last_assistant_topic = ""
    if isinstance(history, list):
        for turn in reversed(history[-4:]):
            if isinstance(turn, dict) and turn.get("topic_id"):
                last_assistant_topic = str(turn["topic_id"])
                break

    is_coach_intake_reply = (
        last_assistant_topic == "guided_coach"
        and not re.search(r"\b(que es|que significa|what is|what does|cuanto es el limite|what is the limit|por que|why)\b", norm_q)
        and bool(
            re.search(
                r"\b(tengo|tengo mi|solo tengo|voy a declarar|declaro|soy soltero|soy soltera|soy casado|soy cabeza|"
                r"no tengo|todavia no|no he llenado|nada todavia|sin hijos|con \d+ hijo|un hijo|dos hijos|"
                r"w-?2|1099|1098|1095-a|hipoteca|uber|doordash|propinas|horas extra|"
                r"i have|i only have|filing as|i am single|i am married|no kids|with \d+ child|haven'?t filled)\b",
                norm_q,
            )
        )
    )

    if (_GUIDED_COACH_RE.search(norm_q) or is_coach_intake_reply) and not re.search(r"\b(que pasa si|what if|simula|simulate|cuanto ahorro|cuanto pago)\b", norm_q):
        return _build_live_guided_coach(
            norm_q=norm_q,
            inp=active_input,
            calc=active_calc,
            vault_docs=vault_docs,
            yr=yr,
            is_es=is_es,
            meta=meta,
            is_intake_reply=is_coach_intake_reply,
        )

    if _ABOUT_HOW_TO_HELP_RE.search(norm_q):
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": (
                f"Cómo te ayudo a llenar tu Form 1040 ({yr})"
                if is_es
                else f"How I Help You Complete Form 1040 ({yr})"
            ),
            "summary": (
                f"¡Sí, con mucho gusto! Soy **TaxPrep IA**, un asistente local integrado que corre **100 % offline en tu computadora** (sin internet ni servidores externos). Te acompaño paso a paso para completar tu **Form 1040 federal ({yr})** con las reglas oficiales del IRS:"
                if is_es
                else f"Yes, gladly! I'm **TaxPrep AI**, a built-in local assistant running **100% offline on your computer** (zero internet or external servers). Here is how I help you step by step with your **{yr} Federal Form 1040**:"
            ),
            "bullets": (
                [
                    "**1. Documentos y Bóveda:** adjunta tus PDFs (W-2, 1099, 1098, 1095-A) en Documentos — las 20 formas compatibles se autodetectan y se cifran con AES-256-GCM.",
                    "**2. Datos Personales e Ingresos:** pregúntame cualquier casilla (ej. *'¿Qué significa Casilla 12 código TP y TT del W-2?'* o *'¿Quién califica como dependiente?'*).",
                    "**3. Diagnóstico en vivo (RAM):** pregúntame *'Explica mi reembolso'*, *'Compara mi Deducción Estándar vs. Schedule A'* o *'¿Por qué califiqué o no para EIC?'* sin exponer tu SSN.",
                    "**4. Simulaciones '¿Qué pasa si…?':** prueba escenarios en RAM sin dañar tu declaración (ej. *'¿Cuánto ahorro si aporto $3,000 a una IRA?'* o *'¿Y si agrego 1 hijo?'*).",
                    "**5. Revisión final:** antes de generar tu paquete oficial del IRS, pregúntame *'¿Qué debo revisar antes de exportar?'*.",
                ]
                if is_es
                else [
                    "**1. Documents & Vault:** attach your PDFs (W-2, 1099, 1098, 1095-A) in Documents—all 20 supported forms are auto-detected and AES-256-GCM encrypted.",
                    "**2. Personal Info & Income:** ask about any box or rule (e.g., *'What do W-2 Box 12 codes TP and TT mean?'* or *'Who qualifies as a dependent?'*).",
                    "**3. Live Diagnostics (RAM):** ask *'Explain my refund'*, *'Compare my Standard vs. Schedule A deduction'*, or *'Why did or didn't I qualify for EIC?'* with zero SSN exposure.",
                    "**4. 'What if…?' Simulations:** test scenarios safely in RAM without altering your saved return (e.g., *'How much would I save if I contribute $3,000 to an IRA?'* or *'What if I add 1 child?'*).",
                    "**5. Final Pre-Export Audit:** before exporting your official IRS PDF packet, ask *'What should I double-check before exporting?'*.",
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr})",
            "action": {"modal": "guide", "label": "Abrir Guía Paso a Paso" if is_es else "Open Step-by-Step Guide"},
            "followups": (
                [
                    "Explica mi reembolso o saldo en este perfil",
                    "¿Qué significa la casilla 12 código TP y TT del W-2?",
                    "¿Qué pasa si gano $5,000 más?",
                    "¿Qué debo revisar antes de exportar?",
                ]
                if is_es
                else [
                    "Explain my refund or balance due in this profile",
                    "What do W-2 Box 12 codes TP and TT mean?",
                    "What if I earn $5,000 more?",
                    "What should I double-check before exporting?",
                ]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    # 1.5) Clear off-topic guard for everyday non-tax questions (jokes, recipes, weather, sports, etc.)
    if _NON_TAX_OFFTOPIC_RE.search(norm_q) and not _ANY_TAX_ANCHOR_RE.search(norm_q):
        return {
            "ok": True,
            "topic_id": "off_topic",
            "title": (
                "Solo estoy preparado para impuestos federales (Form 1040)"
                if is_es
                else "Prepared Exclusively for U.S. Federal Taxes (Form 1040)"
            ),
            "summary": (
                f"Esa pregunta está fuera de mi especialidad. **TaxPrep IA** está diseñado exclusivamente para ayudarte a llenar el **Form 1040 federal del IRS ({yr})**, explicar tus cálculos en memoria RAM y orientarte sobre el uso de TaxPrep Local — no estoy preparado para responder preguntas fuera del tema de impuestos."
                if is_es
                else f"That question is outside my scope. **TaxPrep AI** is built exclusively to help you complete **U.S. Federal Form 1040 ({yr})**, explain your live RAM calculations, and guide you through TaxPrep Local—I am not designed to answer questions outside federal taxes."
            ),
            "bullets": (
                [
                    "Sí puedo ayudarte con: casillas de W-2/1099/1098/1095-A, Deducción Estándar vs. Schedule A (SALT), Schedule 1-A, dependientes, EIC, CTC/8812, prórrogas (4868), planes de pago (9465) y uso de TaxPrep Local.",
                    "También puedo simular escenarios fiscales en RAM como *'¿Cuánto impuesto pago si gano $65,000 siendo Soltero?'* o revisar tu perfil abierto.",
                ]
                if is_es
                else [
                    "I can help with: W-2/1099/1098/1095-A boxes, Standard vs. Schedule A (SALT), Schedule 1-A, dependents, EIC, CTC/8812, extensions (4868), payment plans (9465), and TaxPrep Local features.",
                    "I can also run RAM tax simulations like *'How much tax would I pay if I earn $65,000 as Single?'* or audit your open return.",
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr}) — Alcance Exclusivo IRS 1040" if is_es else f"TaxPrep Local Offline AI ({yr}) — Form 1040 Only Scope",
            "action": None,
            "followups": (
                [
                    "¿Cómo me puedes ayudar a llenar la 1040?",
                    "Explica mi reembolso o saldo en este perfil",
                    "¿Cuánto impuesto pago si gano $65,000 siendo Soltero?",
                    f"¿Cuál es la Deducción Estándar y el límite SALT en {yr}?",
                ]
                if is_es
                else [
                    "How can you help me fill out Form 1040?",
                    "Explain my refund or balance due in this profile",
                    "How much tax would I pay if I earn $65,000 as Single?",
                    f"What are the {yr} Standard Deduction and SALT caps?",
                ]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    # Check prior topic from RAM conversation history for multi-turn follow-ups
    prev_topic = ""
    if isinstance(history, list):
        for turn in reversed(history[-6:]):
            if isinstance(turn, dict) and turn.get("topic_id") and turn["topic_id"] not in ("welcome", "out_of_scope", "no_match", "clarify"):
                tid_hist = str(turn["topic_id"])
                if not tid_hist.startswith("sim_"):
                    prev_topic = tid_hist
                    break

    # 2) Out-of-scope guard for individual state/territorial/corporate tax returns
    if _STATE_RETURN_RE.search(norm_q) and not re.search(
        r"\b(salt|schedule a|5e|property tax|933|bona fide|1040|community property|propiedad ganancial|ganancial|dos estados|two states|mude de estado|moved states|menor de edad|mayoria de edad)\b",
        norm_q,
    ):
        is_pr = bool(re.search(r"\b(hacienda|482|puerto rico)\b", norm_q))
        idx = _get_index(yr)
        if is_pr:
            entry = idx.entries["puerto_rico_federal_rules"]
            return _format_kb_response(entry, is_es, meta)
        return {
            "ok": True,
            "topic_id": "out_of_scope",
            "title": "Alcance: Solo Impuestos Federales del IRS (Form 1040)" if is_es else "Scope: U.S. Federal IRS Form 1040 Only",
            "summary": (
                "TaxPrep Local y este asistente cubren exclusivamente el **Form 1040 federal del IRS** (incluyendo la deducción federal SALT de impuestos estatales en el Schedule A). No cubre planillas estatales individuales ni declaraciones corporativas (1120/1065)."
                if is_es
                else "TaxPrep Local and this assistant cover **U.S. Federal Form 1040** only (including the federal SALT deduction for state/local taxes on Schedule A). Individual state income tax returns and corporate returns (1120/1065) are outside scope."
            ),
            "bullets": (
                [
                    "Para deducir impuestos estatales/locales pagados en tu Form 1040 federal, consulta el límite SALT en Schedule A.",
                    "Para reglas específicas de tu estado, consulta el departamento de hacienda/ingresos estatal correspondiente.",
                ]
                if is_es
                else [
                    "To deduct state/local taxes paid on your federal Form 1040, ask about the Schedule A SALT cap.",
                    "For state-specific filing rules, consult your state Department of Revenue or a licensed CPA.",
                ]
            ),
            "source": "TaxPrep Local Scope & IRS Schedule A (IRC § 164)",
            "action": {"tab": "deductions", "label": "Ir a Schedule A / SALT" if is_es else "Open Schedule A / SALT"},
            "followups": (
                [f"¿Cuál es el límite SALT en {yr}?", "Compara mi Deducción Estándar vs. Schedule A"]
                if is_es
                else [f"What is the SALT deduction cap for {yr}?", "Compare my Standard vs. Schedule A deduction"]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    idx = _get_index(yr)
    is_followup = bool(_FOLLOWUP_RE.search(norm_q)) and len(norm_q) <= 80

    # 2.5) Conversational Memory: status-specific or "where do I enter it?" follow-up on previous topic
    if prev_topic and prev_topic in idx.entries and is_followup:
        mentioned_fs = detect_mentioned_filing_status(norm_q)
        explicit_sim_switch = bool(re.search(r"\b(cambio a|cambiar a|simula|switch to|simulate|\$|000)\b", norm_q))
        if mentioned_fs is not None and prev_topic in _STATUS_SENSITIVE_TOPICS and not explicit_sim_switch:
            status_lead = _build_status_followup_note(prev_topic, mentioned_fs, rules, yr, is_es)
            if status_lead:
                entry = idx.entries[prev_topic]
                resp = _format_kb_response(entry, is_es, meta)
                fs_lbl = _STATUS_LABELS["es" if is_es else "en"][mentioned_fs.value]
                resp["title"] = f"{resp['title']} — {fs_lbl}"
                resp["summary"] = status_lead
                resp["followups"] = (
                    [f"¿Qué pasa si cambio a {fs_lbl}?", "Explica mi reembolso o saldo en este perfil"]
                    if is_es
                    else [f"What if I switch to {fs_lbl}?", "Explain my refund or balance due in this profile"]
                )
                return resp

        if _WHERE_TO_ENTER_RE.search(norm_q) and len(norm_q.split()) <= 10:
            entry = idx.entries[prev_topic]
            resp = _format_kb_response(entry, is_es, meta)
            act_lbl = (resp.get("action") or {}).get("label") or ("la pestaña correspondiente" if is_es else "the matching tab")
            resp["summary"] = (
                f"Para ingresar **{resp['title']}** en TaxPrep Local, ve a **{act_lbl}** usando el botón directo abajo. {resp['summary']}"
                if is_es
                else f"To enter **{resp['title']}** in TaxPrep Local, open **{act_lbl}** using the shortcut button below. {resp['summary']}"
            )
            return resp

        if _FACET_LIMIT_RE.search(norm_q) and len(norm_q.split()) <= 12:
            entry = idx.entries[prev_topic]
            resp = _format_kb_response(entry, is_es, meta)
            limit_bullets = [
                b for b in resp["bullets"]
                if re.search(r"(\$|tope|limite|maximo|umbral|cap|limit|max|threshold|phaseout|agi|magi)", _normalize(b))
            ]
            if limit_bullets:
                resp["title"] = (
                    f"{resp['title']} — Límites y Topes ({yr})"
                    if is_es
                    else f"{resp['title']} — Caps & Income Limits ({yr})"
                )
                resp["summary"] = limit_bullets[0]
                resp["bullets"] = limit_bullets[1:] if len(limit_bullets) > 1 else resp["bullets"][:2]
            return resp

    # 2.75) Built-in TaxPrep & IRS Glossary ("¿Qué es un titular?", "¿Qué es el PMI?", "¿Qué es la 1095-A?")
    glossary_resp = lookup_glossary_term(q_raw, lang=lang, tax_year=yr, meta=meta)
    if glossary_resp is not None:
        return glossary_resp

    # 3) Live RAM What-If Simulator (single, compound, status comparator, W-4 helper & multi-turn chaining)
    sim_resp = try_run_what_if_simulation(
        q_raw,
        lang=lang,
        tax_year=yr,
        active_input=active_input,
        active_calc=active_calc,
        meta=meta,
        history=history,
    )
    if sim_resp is not None:
        return sim_resp

    # 4) Live 1040 profile diagnostic when the user asks about their own open profile (or "¿y en mi caso?" / "¿me aplica?")
    is_refund_tracking_q = bool(
        re.search(
            r"\b(cuanto tarda|cuando llega|cuanto demora|rastreo|rastrear|donde esta mi reembolso|where'?s my refund|track my refund|how long.*refund|21 dias|21 days)\b",
            norm_q,
        )
    )
    is_personal = (
        not is_refund_tracking_q
        and (
            bool(_PERSONAL_RE.search(norm_q))
            or (
                is_followup
                and bool(re.search(r"\b(en mi caso|me aplica|aplica para mi|para mi perfil|in my case|does it apply|does that apply|for my profile)\b", norm_q))
            )
        )
    )
    if active_input is not None and active_calc is not None and is_personal:
        diag_kind = _detect_diagnostic_kind(norm_q, inherited_topic=prev_topic if is_followup else "")
        if diag_kind:
            diag = _build_live_diagnostic(
                diag_kind,
                active_input,
                active_calc,
                rules,
                lang,
                vault_docs=vault_docs,
            )
            diag["ok"] = True
            diag["meta"] = meta
            return diag

    # 5) Hybrid FTS5 + Synonym + Fuzzy Knowledge Base Search
    hits = idx.search(q_raw, limit=3)

    # If user asked a short follow-up with weak direct hits, stay on previous topic
    if (not hits or hits[0][1] < 2.2) and is_followup and prev_topic in idx.entries:
        entry = idx.entries[prev_topic]
        resp = _format_kb_response(entry, is_es, meta)
        pnote = _build_profile_note(entry["id"], active_input, active_calc, rules, is_es)
        if pnote:
            resp["profile_note"] = pnote
        return resp

    # Compound / comparison question combining 2 distinct strong topics
    compound_resp = _try_synthesize_compound_answer(
        norm_q, hits, idx, is_es, meta, active_input, active_calc, rules
    )
    if compound_resp is not None:
        return compound_resp

    # Strong primary match -> answer directly + personalize to active profile
    if hits and hits[0][1] >= 2.6:
        top_id, top_sc = hits[0]
        second_sc = hits[1][1] if len(hits) > 1 else 0.0
        if top_sc >= 5.5 or len(hits) == 1 or top_sc >= second_sc * 1.15:
            entry = idx.entries[top_id]
            resp = _format_kb_response(entry, is_es, meta)
            pnote = _build_profile_note(top_id, active_input, active_calc, rules, is_es)
            if pnote:
                resp["profile_note"] = pnote
            _inject_contextual_sim_chip(resp, top_id, active_input, is_es)
            if len(hits) > 1 and second_sc >= max(3.0, top_sc * 0.65):
                rel = idx.entries[hits[1][0]]
                rel_title = rel["title_es"] if is_es else rel["title_en"]
                resp["related_title"] = rel_title
                resp["related_query"] = _topic_as_question(rel, is_es)
            return resp

    # Level 1 Recovery: Second-pass stem / root normalization search before giving up
    second_hits = idx.search_second_pass(q_raw, limit=3)
    merged: dict[str, float] = {}
    for tid, sc in hits:
        merged[tid] = max(merged.get(tid, 0.0), sc)
    for tid, sc in second_hits:
        merged[tid] = max(merged.get(tid, 0.0), sc)
    ranked_recovery = sorted(merged.items(), key=lambda kv: kv[1], reverse=True)[:3]

    # Clear single winner on second pass -> answer directly with transparent interpretation note
    if ranked_recovery:
        best_id, best_sc = ranked_recovery[0]
        second_sc = ranked_recovery[1][1] if len(ranked_recovery) > 1 else 0.0
        if best_sc >= 3.2 and (len(ranked_recovery) == 1 or best_sc >= second_sc * 1.45):
            entry = idx.entries[best_id]
            resp = _format_kb_response(entry, is_es, meta)
            interp_title = resp["title"]
            prefix = (
                f"*(Interpreté tu pregunta sobre **{interp_title}**)* "
                if is_es
                else f"*(I interpreted your question as **{interp_title}**)* "
            )
            resp["summary"] = prefix + resp["summary"]
            pnote = _build_profile_note(best_id, active_input, active_calc, rules, is_es)
            if pnote:
                resp["profile_note"] = pnote
            _inject_contextual_sim_chip(resp, best_id, active_input, is_es)
            if len(ranked_recovery) > 1 and second_sc >= 1.2:
                rel = idx.entries[ranked_recovery[1][0]]
                resp["related_title"] = rel["title_es"] if is_es else rel["title_en"]
                resp["related_query"] = _topic_as_question(rel, is_es)
            return resp

        # Level 2 Recovery: Ambiguous / moderate similarity -> ask "Did you mean...?" with clickable rephrased questions
        plausible = [(tid, sc) for tid, sc in ranked_recovery if sc >= 0.8]
        glossary_chips = suggest_glossary_chips(q_raw, is_es=is_es, limit=3)
        rephrased_chips: list[str] = []
        for tid, _ in plausible[:3]:
            q_chip = _topic_as_question(idx.entries[tid], is_es)
            if q_chip and q_chip not in rephrased_chips:
                rephrased_chips.append(q_chip)
        for gc in glossary_chips:
            if gc not in rephrased_chips and len(rephrased_chips) < 3:
                rephrased_chips.append(gc)
        if rephrased_chips:
            return {
                "ok": True,
                "topic_id": "clarify",
                "title": (
                    "¿Quisiste preguntar alguna de estas opciones?"
                    if is_es
                    else "Did you mean one of these questions?"
                ),
                "summary": (
                    "No encontré una coincidencia exacta para tu pregunta. Para evitar darte un dato fiscal incorrecto, haz clic en la opción más cercana o replantéala mencionando el formulario o tema:"
                    if is_es
                    else "I didn't find an exact match for your question. To avoid giving inaccurate tax guidance, click the closest rephrased option below or rephrase with a form number or topic:"
                ),
                "bullets": (
                    [
                        "Consejo: incluir el formulario (`W-2`, `1099`, `1098`, `1095-A`, `4868`), un escenario (`¿Qué pasa si gano $5,000 más?`) o el concepto (`propinas`, `SALT`, `dependientes`, `oficina en casa`, `custodia`) mejora la precisión al instante."
                    ]
                    if is_es
                    else [
                        "Tip: including a form number (`W-2`, `1099`, `1098`, `1095-A`, `4868`), a scenario (`What if I earn $5,000 more?`), or key concept (`tips`, `SALT`, `dependents`, `home office`, `custody`) gives an instant exact match."
                    ]
                ),
                "source": f"TaxPrep Local Offline AI ({yr}) — Smart Clarification",
                "action": None,
                "followups": rephrased_chips,
                "live_diagnostic": False,
                "meta": meta,
            }

    # Also check close glossary suggestions even when FTS5 had 0 hits (avoids false "Outside federal tax scope")
    fallback_glossary_chips = suggest_glossary_chips(q_raw, is_es=is_es, limit=3)
    if fallback_glossary_chips:
        return {
            "ok": True,
            "topic_id": "clarify",
            "title": (
                "¿Quisiste preguntar alguna de estas opciones?"
                if is_es
                else "Did you mean one of these questions?"
            ),
            "summary": (
                "Encontré términos muy cercanos en el diccionario de TaxPrep. Haz clic en la opción que buscas o escribe tu pregunta con más detalle:"
                if is_es
                else "I found closely related terms in the TaxPrep glossary. Click the option you meant or add a bit more detail:"
            ),
            "bullets": (
                [
                    "También puedes preguntar **'¿Qué te puedo preguntar?'** para ver todas las categorías del diccionario, simulaciones y guías."
                ]
                if is_es
                else [
                    "You can also ask **'What can I ask you?'** to see all glossary categories, simulations, and guides."
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr}) — Smart Clarification",
            "action": None,
            "followups": fallback_glossary_chips,
            "live_diagnostic": False,
            "meta": meta,
        }

    # Level 3 Recovery: Completely vague / unmatched -> clearly state IRS 1040-only scope + rephrasing guide
    return {
        "ok": True,
        "topic_id": "no_match",
        "title": (
            "Fuera de tema o sin coincidencia en impuestos federales"
            if is_es
            else "Outside federal tax scope or no exact match"
        ),
        "summary": (
            "**TaxPrep IA** está preparado únicamente para responder preguntas sobre **impuestos federales del IRS (Form 1040)** y el uso de TaxPrep Local. Si tu consulta es sobre otro tema ajeno a impuestos, no puedo responderla; si sí se relaciona con tu declaración 1040, intenta replantearla así:"
            if is_es
            else "**TaxPrep AI** is prepared exclusively for **U.S. Federal IRS Form 1040 taxes** and TaxPrep Local usage. If your question is outside tax topics, I cannot answer it; if it is about your 1040 return, try rephrasing it like this:"
        ),
        "bullets": (
            [
                "Menciona el formulario o concepto federal (ej.: `W-2`, `1099-NEC`, `1098`, `1095-A`, `propinas`, `SALT`, `dependientes`, `custodia`, `oficina en casa`, `becas` o `respaldo .zip`).",
                "También puedes simular escenarios en RAM: `¿Qué pasa si gano $5,000 más?`, `¿Cuánto ahorro si aporto $3,000 a una IRA?` o `¿Y si agrego 1 hijo?`.",
            ]
            if is_es
            else [
                "Include a federal form or topic (e.g., `W-2`, `1099-NEC`, `1098`, `1095-A`, `tips`, `SALT`, `dependents`, `custody`, `home office`, `scholarships`, or `.zip backup`).",
                "You can also simulate scenarios in RAM: `What if I earn $5,000 more?`, `How much would I save if I contribute $3,000 to an IRA?`, or `What if I add 1 child?`.",
            ]
        ),
        "source": f"TaxPrep Local Offline AI ({yr}) — Zero-Hallucination Guard",
        "action": None,
        "followups": (
            [
                "Explica mi reembolso o saldo en este perfil",
                "¿Qué pasa si gano $5,000 más?",
                f"¿Cuál es la Deducción Estándar y el límite SALT en {yr}?",
                "¿Quién califica como dependiente?",
            ]
            if is_es
            else [
                "Explain my refund or balance due in this profile",
                "What if I earn $5,000 more?",
                f"What are the {yr} Standard Deduction and SALT caps?",
                "Who qualifies as a dependent?",
            ]
        ),
        "live_diagnostic": False,
        "meta": meta,
    }


def _build_live_guided_coach(
    *,
    norm_q: str,
    inp: Optional[TaxReturnInput],
    calc: Optional[Form1040Result],
    vault_docs: Optional[list[dict[str, Any]]],
    yr: int,
    is_es: bool,
    meta: dict[str, Any],
    is_intake_reply: bool = False,
) -> dict[str, Any]:
    """Interactive RAM-aware step-by-step coach that proactively asks helpful questions,
    understands the user's document/status answers, and tracks completed steps in RAM.
    """
    has_profile = inp is not None and calc is not None
    tp = inp.taxpayer if inp else None
    sp = inp.spouse if inp else None
    fs = inp.filing_status if inp else FilingStatus.SINGLE

    # Inspect live completion state strictly in RAM (NEVER print SSN/EIN/bank numbers!)
    missing_personal_es: list[str] = []
    missing_personal_en: list[str] = []
    if tp is not None:
        if not (tp.first_name or "").strip() or not (tp.last_name or "").strip():
            missing_personal_es.append("nombre y apellido")
            missing_personal_en.append("first & last name")
        if not (tp.ssn or "").strip():
            missing_personal_es.append("SSN/ITIN")
            missing_personal_en.append("SSN/ITIN")
        if not (tp.dob or "").strip():
            missing_personal_es.append("fecha de nacimiento")
            missing_personal_en.append("date of birth")
        if fs == FilingStatus.MFJ and sp is not None:
            if not (sp.first_name or "").strip() or not (sp.ssn or "").strip():
                missing_personal_es.append("datos del cónyuge (MFJ)")
                missing_personal_en.append("spouse info (MFJ)")
    else:
        missing_personal_es.append("datos personales")
        missing_personal_en.append("personal info")

    step1_ok = has_profile and len(missing_personal_es) == 0
    vault_count = len(
        [d for d in (vault_docs or []) if d.get("doc_type") not in ("FORM-1040", "TEXTODOCX", "NOTE")]
    )
    total_income = float(calc.line_9_total_income or 0.0) if calc else 0.0
    step3_ok = has_profile and total_income > 0.0
    w2_count = len(inp.w2s or []) if inp else 0
    nec_count = len(inp.form_1099_necs or []) if inp else 0
    mort_count = len(inp.form_1098_mortgages or []) if inp else 0

    sch1a_val = float(calc.line_13a_sch1a_deductions or 0.0) if calc else 0.0
    sch1_adj = float(calc.schedule_1.line_26_total_adjustments or 0.0) if calc else 0.0
    has_dd = bool(
        inp
        and (inp.routing_number or "").strip()
        and (inp.account_number or "").strip()
        and (inp.account_type or "").strip() in ("checking", "savings")
    )
    refund_val = float(calc.line_35a_refund or 0.0) if calc else 0.0
    owed_val = float(calc.line_37_amount_owed or 0.0) if calc else 0.0
    need_dd_reminder = refund_val > 0.0 and not has_dd

    # A) Personalized Intake Roadmap when the user answers the coach's questions about their status/docs
    said_missing_w2 = bool(re.search(r"\b(no tengo mi w-?2|todavia no tengo.*w-?2|aun no tengo.*w-?2|don'?t have my w-?2|no w-?2 yet)\b", norm_q))
    mentioned_fs = detect_mentioned_filing_status(norm_q)
    mentioned_w2 = bool(re.search(r"\bw-?2\b", norm_q)) and not said_missing_w2
    mentioned_1099nec = bool(re.search(r"\b(1099-?nec|1099|uber|doordash|instacart|lyft|cuenta propia|negocio|freelance)\b", norm_q))
    mentioned_1098 = bool(re.search(r"\b(1098(?!-?(?:t|e|vli))|hipoteca|mortgage)\b", norm_q))
    mentioned_1095a = bool(re.search(r"\b(1095-?a|obamacare|marketplace|seguro medico)\b", norm_q))
    mentioned_1098t = bool(re.search(r"\b(1098-?t|universidad|estudios|tuition)\b", norm_q))
    mentioned_1098vli = bool(re.search(r"\b(1098-?vli|prestamo de auto|auto nuevo|car loan)\b", norm_q))
    mentioned_int_div = bool(re.search(r"\b(1099-?int|1099-?div|intereses del banco|dividendos)\b", norm_q))
    mentioned_kids = bool(re.search(r"\b(hijo|hija|hijos|hijas|dependiente|dependientes|bebe|nino|child|children|kid|kids|dependent)\b", norm_q)) and not bool(re.search(r"\b(sin hijos|no tengo hijos|sin dependientes|no kids|no dependents)\b", norm_q))
    explicit_intake_phrase = bool(re.search(r"\b(solo tengo mi w-?2|si,? tengo mi w-?2|voy a declarar como|voy a llenar como|i only have my w-?2|yes,? i have my w-?2)\b", norm_q))
    has_intake_details = any((said_missing_w2, mentioned_fs, mentioned_w2, mentioned_1099nec, mentioned_1098, mentioned_1095a, mentioned_1098t, mentioned_1098vli, mentioned_int_div, mentioned_kids))

    if (is_intake_reply or explicit_intake_phrase) and has_intake_details and not re.search(r"\b(ya llene|ya puse|ya ingrese|ya termine|i finished|i entered)\b", norm_q):
        docs_es: list[str] = []
        docs_en: list[str] = []
        if mentioned_w2:
            docs_es.append("W-2")
            docs_en.append("W-2")
        if mentioned_1099nec:
            docs_es.append("1099-NEC / Cuenta Propia")
            docs_en.append("1099-NEC / Self-Employment")
        if mentioned_1098:
            docs_es.append("Form 1098 (Hipoteca)")
            docs_en.append("Form 1098 (Mortgage)")
        if mentioned_1095a:
            docs_es.append("Form 1095-A (Mercado / ACA)")
            docs_en.append("Form 1095-A (ACA Marketplace)")
        if mentioned_1098t:
            docs_es.append("Form 1098-T (Educación)")
            docs_en.append("Form 1098-T (Education)")
        if mentioned_1098vli:
            docs_es.append("Form 1098-VLI (Auto nuevo)")
            docs_en.append("Form 1098-VLI (New Car Loan)")
        if mentioned_int_div:
            docs_es.append("1099-INT / 1099-DIV")
            docs_en.append("1099-INT / 1099-DIV")

        fs_lbl_es = _STATUS_LABELS["es"][mentioned_fs.value] if mentioned_fs else None
        fs_lbl_en = _STATUS_LABELS["en"][mentioned_fs.value] if mentioned_fs else None

        if is_es:
            tags = []
            if fs_lbl_es:
                tags.append(f"**{fs_lbl_es}**")
            if mentioned_kids:
                tags.append("**dependientes/hijos**")
            if docs_es:
                tags.append(f"**{', '.join(docs_es)}**")
            plan_bullets: list[str] = []
            if not step1_ok:
                fs_step = f"elige **{fs_lbl_es}** arriba a la izquierda" if fs_lbl_es else "selecciona tu **Estado Civil** arriba a la izquierda"
                kid_step = " y agrega a tus **hijos/dependientes** (con su SSN y fecha de nacimiento)" if mentioned_kids else ""
                plan_bullets.append(f"**1. Datos Personales y Dependientes:** {fs_step}, llena tu nombre, SSN, fecha de nacimiento y dirección{kid_step}.")
                if mentioned_fs == FilingStatus.SINGLE and mentioned_kids:
                    plan_bullets.append("💡 **Tip útil:** si eres soltero con hijos y pagas más de la mitad de los gastos del hogar, pregúntame *'¿Me conviene más declarar Soltero o Cabeza de Familia?'* — podría ahorrarte impuestos.")
            else:
                plan_bullets.append("✅ **1. Datos Personales:** ya los tienes completos en este perfil.")
            if said_missing_w2:
                plan_bullets.append("**2. Mientras llega tu W-2:** puedes llenar tus Datos Personales ahora; contacta a RR. HH./nómina o revisa tu portal (ADP/Workday), y si pasa mediados de febrero llama al IRS (`800-829-1040`) o usa el **Form 4852** con tu último talonario.")
            elif docs_es:
                plan_bullets.append(f"**2. Documentos (Bóveda — opcional):** adjunta los PDFs de **{', '.join(docs_es)}** para abrirlos lado a lado mientras escribes tus números.")
                ing_items = []
                if mentioned_w2:
                    ing_items.append("**W-2** (Casillas 1, 2 y 12 si tiene códigos TP/TT)")
                if mentioned_1099nec:
                    ing_items.append("**1099-NEC + gastos del negocio** (Schedule C y millas 2026)")
                if mentioned_1098:
                    ing_items.append("**Form 1098** (Casillas 1 interés, 2 balance, 3 fecha, 5 PMI y 10 impuestos a la propiedad)")
                if mentioned_int_div:
                    ing_items.append("**1099-INT / 1099-DIV**")
                if ing_items:
                    plan_bullets.append(f"**3. Ingresos y Formularios:** registra {'; '.join(ing_items)}.")
                if mentioned_1098vli:
                    plan_bullets.append("**4. Schedule 1-A:** ingresa tu **Form 1098-VLI** (interés de préstamo de auto nuevo ensamblado en EE. UU., hasta $10,000).")
                if mentioned_1095a or mentioned_1098t:
                    extra_cr = []
                    if mentioned_1095a:
                        extra_cr.append("**Form 1095-A / 8962** (seguro médico)")
                    if mentioned_1098t:
                        extra_cr.append("**Form 1098-T / 8863** (créditos educativos)")
                    plan_bullets.append(f"**4. Deducciones y Créditos:** ingresa {' y '.join(extra_cr)} para que el cálculo del 1040 quede completo.")
            plan_bullets.append("💬 **¿Empezamos ahora?** Usa el botón azul de abajo para ir directo a ese paso y, apenas lo termines, dime **'Ya lo llené, ¿qué sigue?'**. Mientras avanzas, si te surge cualquier duda con alguna pregunta, un encasillado para marcar o el significado de cualquier palabra en la aplicación, **no dudes en preguntarme — aquí estoy para ayudarte**.")
            next_tab = "personal" if not step1_ok else "income"
            next_lbl = "Ir al Paso 1: Datos Personales" if not step1_ok else "Ir al Paso 3: Ingresos y Formularios"
            return {
                "ok": True,
                "topic_id": "guided_coach",
                "title": f"Tu Plan Personalizado para el Form 1040 ({yr})",
                "summary": (
                    f"¡Excelente, gracias por contarme! Con {', '.join(tags) if tags else 'tu información'}, ya armé **tu ruta exacta en TaxPrep Local** paso por paso:"
                ),
                "bullets": plan_bullets,
                "source": f"Copiloto Interactivo Personalizado en RAM ({yr}) — TaxPrep Local",
                "action": {"tab": next_tab, "label": next_lbl},
                "followups": [
                    "Ya llené mis datos personales, ¿qué sigue?",
                    "Ya ingresé mi W-2, ¿qué sigue?",
                    "¿Qué otras deducciones puedo aplicar?",
                ],
                "live_diagnostic": True,
                "meta": meta,
            }

        tags_en = []
        if fs_lbl_en:
            tags_en.append(f"**{fs_lbl_en}**")
        if mentioned_kids:
            tags_en.append("**dependents/children**")
        if docs_en:
            tags_en.append(f"**{', '.join(docs_en)}**")
        plan_en: list[str] = []
        if not step1_ok:
            fs_step_en = f"pick **{fs_lbl_en}** at top-left" if fs_lbl_en else "select your **Filing Status** at top-left"
            kid_step_en = " and add your **children/dependents** (SSN + DOB)" if mentioned_kids else ""
            plan_en.append(f"**1. Personal & Dependents:** {fs_step_en}, enter your name, SSN, date of birth, and address{kid_step_en}.")
            if mentioned_fs == FilingStatus.SINGLE and mentioned_kids:
                plan_en.append("💡 **Helpful tip:** if you are unmarried with a child and pay >50% of household upkeep, ask me *'Should I file Single or Head of Household?'* — it may save you tax.")
        else:
            plan_en.append("✅ **1. Personal Info:** already complete on this profile.")
        if said_missing_w2:
            plan_en.append("**2. While waiting for your W-2:** you can finish Personal Info now; contact HR/payroll (or check ADP/Workday), and if mid-February passes call the IRS (`800-829-1040`) or use **Form 4852** with your final paystub.")
        elif docs_en:
            plan_en.append(f"**2. Documents (Vault — optional):** attach PDFs for **{', '.join(docs_en)}** to view side-by-side while typing.")
            plan_en.append(f"**3. Income & Deductions:** enter your **{', '.join(docs_en)}** and TaxPrep will calculate Form 1040, Standard vs. Schedule A, and credits automatically.")
        plan_en.append("💬 **Ready to start?** Click the button below to jump straight there, and once done tell me **'I finished that step, what's next?'**. As you fill things out, if you ever have a doubt about any question, checkbox, or word in the app, **don't hesitate to ask — I'm right here to help**.")
        next_tab_en = "personal" if not step1_ok else "income"
        next_lbl_en = "Go to Step 1: Personal Info" if not step1_ok else "Go to Step 3: Income & Forms"
        return {
            "ok": True,
            "topic_id": "guided_coach",
            "title": f"Your Personalized Form 1040 Roadmap ({yr})",
            "summary": f"Got it — thanks for sharing! Based on {', '.join(tags_en) if tags_en else 'your details'}, here is **your tailored step-by-step plan in TaxPrep Local**:",
            "bullets": plan_en,
            "source": f"Live Personalized RAM Coach ({yr}) — TaxPrep Local",
            "action": {"tab": next_tab_en, "label": next_lbl_en},
            "followups": [
                "I finished my personal info, what's next?",
                "I entered my W-2, what's next?",
                "What other deductions can I claim in 2026?",
            ],
            "live_diagnostic": True,
            "meta": meta,
        }

    # Detect if user just reported completing a specific stage
    reported_done = bool(re.search(r"\b(ya llene|ya puse|ya ingrese|ya agregue|ya subi|ya adjunte|ya termine|ya complete|ya revise|listo con|i finished|i completed|i entered|i added|i uploaded|done with)\b", norm_q))
    just_personal = reported_done and bool(re.search(r"\b(datos personales|personal|perfil|nombre|ssn|dependiente|dependientes|dependent|profile)\b", norm_q))
    just_vault = reported_done and bool(re.search(r"\b(documento|documentos|boveda|pdf|pdfs|vault|adjunt|subi|upload|attach)\b", norm_q))
    just_income = reported_done and bool(re.search(r"\b(w-?2|1099|ingreso|ingresos|salario|sueldo|income|wage|wages)\b", norm_q))
    just_sch1 = reported_done and bool(re.search(r"\b(schedule 1|1-a|1a|propina|hora extra|ira|hsa|1098-vli|auto|senior)\b", norm_q))
    just_deductions = reported_done and bool(re.search(r"\b(deduccion|deducciones|credito|creditos|hipoteca|1098|deposito directo|banco|firma|deduction|credit|mortgage|direct deposit|bank|signature)\b", norm_q))
    is_first_time = bool(re.search(r"\b(primera vez|que debo hacer primero|que hago primero|por donde empiezo|no he llenado nada|aun no empiezo|todavia no empiezo|me puedes ayudar|puedes ayudarme|ayudame|me puedes guiar|puedes guiarme|me puedes asistir|first time|can you help me|help me|guide me|walk me through|what should i do first|where do i start|haven'?t started|nothing entered yet)\b", norm_q))

    # Decide which stage to coach right now
    if just_deductions:
        target_stage = 6
    elif just_sch1:
        target_stage = 5
    elif just_income:
        target_stage = 4
    elif just_vault:
        target_stage = 3
    elif just_personal:
        target_stage = 3 if step1_ok else 1
    elif not step1_ok:
        target_stage = 1
    elif not step3_ok:
        target_stage = 3
    elif need_dd_reminder:
        target_stage = 5
    else:
        target_stage = 6

    # Build concise live progress tracker (zero PII!)
    if is_es:
        p1 = "✅ **Paso 1 — Datos Personales y Dependientes:** completo." if step1_ok else f"👉 **Paso 1 — Datos Personales y Dependientes:** pendiente ({', '.join(missing_personal_es)})."
        p2 = f"✅ **Paso 2 — Documentos / Bóveda (opcional):** {vault_count} PDF(s) adjunto(s)." if vault_count > 0 else "⬜ **Paso 2 — Documentos / Bóveda (opcional):** puedes adjuntar tus PDFs para verlos lado a lado o saltar directo al Paso 3 si los tienes en papel."
        p3 = f"✅ **Paso 3 — Ingresos y Formularios:** {_fmt_money(total_income)} registrados ({w2_count} W-2, {nec_count} 1099-NEC, {mort_count} Form 1098)." if step3_ok else "👉 **Paso 3 — Ingresos y Formularios:** pendiente ($0.00 en ingresos todavía)."
        p4 = f"✅ **Paso 4 — Schedule 1 y 1-A ({yr}):** ajustes/deducciones activas ({_fmt_money(sch1_adj + sch1a_val)})." if (sch1_adj + sch1a_val) > 0 else f"⬜ **Paso 4 — Schedule 1 y 1-A ({yr}, opcional):** revísalo solo si tienes IRA/HSA, préstamo estudiantil, propinas `TP`, horas extra `TT`, auto nuevo `1098-VLI` o 65+ años."
        if step3_ok and not need_dd_reminder:
            p5 = "✅ **Paso 5 — Deducciones, Créditos y Pagos:** cálculo listo" + (" y Depósito Directo configurado." if has_dd else ".")
        elif need_dd_reminder:
            p5 = "👉 **Paso 5 — Deducciones, Créditos y Pagos:** tienes reembolso estimado — revisa tus créditos y configura tu **Depósito Directo (Líneas 35b–35d)** si deseas recibirlo en tu banco."
        else:
            p5 = "⬜ **Paso 5 — Deducciones, Créditos y Pagos:** hipoteca/Schedule A, créditos (Hijos/EIC/1095-A), depósito directo y firma."
        p6 = "👉 **Paso 6 — PDFs Oficiales del IRS:** revisa los 6 puntos de la Lista Pre-Exportación (incluido el **Resumen Línea por Línea 1040**) y guarda tu paquete PDF o copia tus datos a **IRS Free File**."

        ack = ""
        if just_personal:
            ack = (
                "¡Excelente avance con tus Datos Personales! "
                if step1_ok
                else f"¡Buen avance! Solo falta completar en Datos Personales: **{', '.join(missing_personal_es)}**. "
            )
        elif just_vault:
            ack = "¡Perfecto! Ahora que tienes tus documentos en la Bóveda, podrás abrir cualquier PDF lado a lado mientras llenas tus formularios. "
        elif just_income:
            ack = (
                f"¡Muy bien! Ya veo **{_fmt_money(total_income)}** calculados en tu perfil en memoria RAM. "
                if step3_ok
                else "Asegúrate de guardar el monto en tu tarjeta W-2 / 1099 (todavía veo $0.00 en el cálculo). "
            )
        elif just_sch1:
            ack = "¡Genial! Con Schedule 1 y 1-A revisados, ya casi terminas. "
        elif just_deductions:
            ack = "¡Excelente! Ya pasaste por Deducciones, Créditos y Pagos. "

        coach_intro = (
            f"**¡Sí, con mucho gusto!** Te ayudo y te guío paso a paso en vivo mientras llenas tu **Form 1040 ({yr})** en TaxPrep Local. "
            "Ve contándome qué has llenado y qué documentos tienes; además, si en cualquier momento te surge duda con una pregunta, un encasillado para marcar o el significado de alguna palabra en la aplicación, **no dudes en preguntarme**. "
            if is_first_time
            else ack
        )

        if target_stage == 1:
            summary = coach_intro + "**Tu primer paso ahora:** entra a **Datos Personales y Dependientes** (menú izquierdo), elige tu **Estado Civil** arriba a la izquierda y completa tu nombre, SSN, fecha de nacimiento, dirección y dependientes."
            coach_q = "💬 **Para guiarte a tu medida, cuéntame:** ¿qué has hecho o llenado hasta ahora? **¿Con qué estado civil vas a llenar el Form 1040** (Soltero, Casado en Conjunto, Cabeza de Familia…)? **¿Tienes tu W-2 contigo y qué otros documentos tienes** (1099, 1098 de hipoteca, 1095-A o hijos dependientes)?"
            action = {"tab": "personal", "label": "Ir al Paso 1: Datos Personales"}
            followups = [
                "Ya llené mis datos personales, ¿qué sigue?",
                "Tengo mi W-2 y mi 1098, voy a declarar Soltero",
                "¿Cuáles son los 5 estados civiles federales?",
            ]
        elif target_stage == 3:
            summary = coach_intro + "**Tu siguiente paso ahora:** si tienes PDFs (W-2, 1099, 1098, 1095-A), puedes adjuntarlos opcionalmente en **Documentos** para verlos lado a lado — o ir directo a **Ingresos y Formularios** y pulsar `+ Agregar W-2` (o el formulario que tengas)."
            coach_q = "💬 **Cuéntame para guiarte mejor:** **¿tienes tu W-2 contigo?** ¿Qué otros documentos tienes este año (por ejemplo, **1099-NEC** por cuenta propia/Uber, **1098** de hipoteca, **1099-INT/DIV** del banco, **1095-A** de seguro médico o **1098-T** de estudios)?"
            action = {"tab": "income", "label": "Ir al Paso 3: Ingresos y Formularios"}
            followups = [
                "Ya ingresé mi W-2, ¿qué sigue?",
                "Todavía no tengo mi W-2",
                "Explica las casillas del W-2 (1, 2, 12 y 17)",
            ]
        elif target_stage == 4:
            summary = coach_intro + f"**Tu siguiente paso ahora:** revisa **Schedule 1 y 1-A ({yr})** por si te aplica alguna deducción extra (IRA, HSA, préstamo estudiantil, propinas `TP`, horas extra `TT`, auto nuevo `1098-VLI` o adulto mayor 65+). Si nada de eso te aplica, pasa directo a **Deducciones, Créditos y Pagos**."
            coach_q = "💬 **Antes de seguir, dime:** ¿tu W-2 muestra códigos **TP (propinas)** o **TT (horas extra)** en la Casilla 12, pagaste interés de auto nuevo (**1098-VLI**) o aportaste a una **IRA / HSA**?"
            action = {"tab": "sch1_1a", "label": "Ir al Paso 4: Schedule 1 y 1-A"}
            followups = [
                "Ya revisé Schedule 1 y 1-A, ¿qué sigue?",
                "¿Qué otras deducciones puedo aplicar?",
                "Ya revisé deducciones y créditos, ¿qué hago ahora?",
            ]
        elif target_stage == 5:
            summary = coach_intro + "**Tu siguiente paso ahora:** entra a **Deducciones, Créditos y Pagos** para verificar tu hipoteca/Schedule A, créditos (Hijos, EIC, 1095-A), donativos en efectivo Línea 12f y configurar tu **Depósito Directo** (si esperas reembolso)."
            coach_q = "💬 **Una pregunta rápida:** ¿tienes hipoteca (`1098`), donativos en efectivo a caridad o seguro del Mercado (`1095-A`)? ¿Quieres configurar **Depósito Directo** para recibir tu reembolso en tu banco?"
            action = {"tab": "deductions", "label": "Ir al Paso 5: Deducciones y Pagos"}
            followups = [
                "Ya revisé deducciones y créditos, ¿qué hago ahora?",
                "¿Cómo puedo bajar mis impuestos legalmente?",
                "¿Debo firmar en la aplicación o a mano?",
            ]
        else:
            outcome_txt = (
                f"Reembolso estimado de **{_fmt_money(refund_val)}**" if refund_val > 0
                else f"Saldo a pagar de **{_fmt_money(owed_val)}**" if owed_val > 0
                else "Balance **$0.00**"
            )
            summary = (
                coach_intro
                + f"**¡Estás listo para el Paso Final!** Tu perfil actual muestra {outcome_txt}. "
                "Ve a **PDFs Oficiales del IRS**, completa los 6 puntos de la **Lista Pre-Exportación** (pulsa **Revisar Resumen Línea por Línea 1040** para verificar o copiar tus cifras a **IRS Free File**) y genera tu paquete PDF oficial."
            )
            coach_q = "💬 **Antes de cerrar tu declaración:** ¿quieres que revise si hay alertas antes de exportar, o que busque **oportunidades legales para bajar tus impuestos** en este perfil?"
            action = {"tab": "export", "label": "Ir al Paso 6: PDFs Oficiales del IRS"}
            followups = [
                "¿Qué debo revisar antes de exportar?",
                "¿Cómo puedo bajar mis impuestos legalmente?",
                "¿Debo firmar en la aplicación o a mano?",
            ]

        return {
            "ok": True,
            "topic_id": "guided_coach",
            "title": f"Guía Interactiva Paso a Paso — Paso {target_stage} de 6 ({yr})",
            "summary": summary,
            "bullets": [
                p1, p2, p3, p4, p5, p6, coach_q,
                "🤝 **Recuerda:** si mientras llenas cualquier pantalla tienes duda con una casilla, un encasillado para marcar o el significado de alguna palabra (por ejemplo *Titular*, *EIN*, *PMI*, *Discap. perm.* o *Autorizar a tercero*), solo escríbemelo aquí y te lo aclaro al instante.",
            ],
            "source": f"Copiloto Interactivo en Vivo RAM ({yr}) — TaxPrep Local 100 % Offline",
            "action": action,
            "followups": followups,
            "live_diagnostic": True,
            "meta": meta,
        }

    # English interactive guided coach
    p1 = "✅ **Step 1 — Personal & Dependents:** complete." if step1_ok else f"👉 **Step 1 — Personal & Dependents:** pending ({', '.join(missing_personal_en)})."
    p2 = f"✅ **Step 2 — Documents / Vault (optional):** {vault_count} PDF(s) attached." if vault_count > 0 else "⬜ **Step 2 — Documents / Vault (optional):** attach your PDFs for side-by-side viewing, or skip straight to Step 3 if using paper forms."
    p3 = f"✅ **Step 3 — Income & Forms:** {_fmt_money(total_income)} entered ({w2_count} W-2, {nec_count} 1099-NEC, {mort_count} Form 1098)." if step3_ok else "👉 **Step 3 — Income & Forms:** pending ($0.00 income entered yet)."
    p4 = f"✅ **Step 4 — Schedule 1 & 1-A ({yr}):** active adjustments/deductions ({_fmt_money(sch1_adj + sch1a_val)})." if (sch1_adj + sch1a_val) > 0 else f"⬜ **Step 4 — Schedule 1 & 1-A ({yr}, optional):** check only if you have IRA/HSA, student loans, tips `TP`, overtime `TT`, new car loan `1098-VLI`, or age 65+."
    if step3_ok and not need_dd_reminder:
        p5 = "✅ **Step 5 — Deductions, Credits & Payments:** calculated" + (" and Direct Deposit configured." if has_dd else ".")
    elif need_dd_reminder:
        p5 = "👉 **Step 5 — Deductions, Credits & Payments:** you have an estimated refund — review credits and enter **Direct Deposit (Lines 35b–35d)** if you want bank deposit."
    else:
        p5 = "⬜ **Step 5 — Deductions, Credits & Payments:** mortgage/Schedule A, credits (CTC/EIC/1095-A), direct deposit, and signature."
    p6 = "👉 **Step 6 — Official IRS PDFs:** verify the 6-item Pre-Export Checklist (including **Line-by-Line Form 1040 Summary**) and save your official IRS PDF packet or copy values into **IRS Free File**."

    ack_en = ""
    if just_personal:
        ack_en = "Great job on your Personal Info! " if step1_ok else f"Good start! Still missing under Personal Info: **{', '.join(missing_personal_en)}**. "
    elif just_vault:
        ack_en = "Awesome! With your PDFs in the Vault, you can open any form side-by-side while entering Income. "
    elif just_income:
        ack_en = f"Great! I see **{_fmt_money(total_income)}** calculated live in RAM. " if step3_ok else "Make sure your W-2 / 1099 amount is entered (I still see $0.00 in income). "
    elif just_sch1:
        ack_en = "Nice! With Schedule 1 & 1-A checked, you're almost done. "
    elif just_deductions:
        ack_en = "Excellent! You've reviewed Deductions, Credits & Payments. "

    coach_intro_en = (
        f"**Yes, gladly!** I'll help and guide you step by step live as you complete your **{yr} Form 1040** in TaxPrep Local. "
        "Tell me what you've filled out and which documents you have handy—and anytime you have a doubt about any question, checkbox, or word in the app, **please don't hesitate to ask**. "
        if is_first_time
        else ack_en
    )

    if target_stage == 1:
        summary_en = coach_intro_en + "**Your first step now:** open **Personal & Dependents** (left sidebar), select your **Filing Status** at top-left, and enter your name, SSN, date of birth, address, and dependents."
        coach_q_en = "💬 **To tailor your steps, tell me:** what have you filled out so far? **Which filing status will you use** (Single, Married Filing Jointly, Head of Household…)? **Do you have your W-2 handy, and what other forms do you have** (1099, 1098 mortgage, 1095-A, or dependents)?"
        action_en = {"tab": "personal", "label": "Go to Step 1: Personal Info"}
        followups_en = ["I finished my personal info, what's next?", "I have my W-2 and 1098, filing Single", "Explain the 5 federal filing statuses"]
    elif target_stage == 3:
        summary_en = coach_intro_en + "**Your next step now:** optionally attach your W-2/1099/1098/1095-A PDFs in **Documents** for side-by-side viewing — or go straight to **Income & Forms** and click `+ Add W-2` (or your other tax forms)."
        coach_q_en = "💬 **Quick question so I can guide you:** **do you have your W-2 with you?** What other forms did you receive this year (e.g., **1099-NEC** / Uber, **1098** mortgage, **1099-INT/DIV**, **1095-A** health insurance, or **1098-T** tuition)?"
        action_en = {"tab": "income", "label": "Go to Step 3: Income & Forms"}
        followups_en = ["I entered my W-2, what's next?", "I don't have my W-2 yet", "Explain Form W-2 boxes (1, 2, 12 & 17)"]
    elif target_stage == 4:
        summary_en = coach_intro_en + f"**Your next step now:** check **Schedule 1 & 1-A ({yr})** if you have IRA/HSA, student loan interest, tips (`TP`), overtime (`TT`), eligible new car loan interest (`1098-VLI`), or age 65+ — otherwise move straight to **Deductions, Credits & Payments**."
        coach_q_en = "💬 **Before moving on:** does your W-2 have Box 12 codes **TP (tips)** or **TT (overtime)**, did you finance a new car (**1098-VLI**), or contribute to an **IRA / HSA**?"
        action_en = {"tab": "sch1_1a", "label": "Go to Step 4: Schedule 1 & 1-A"}
        followups_en = ["I checked Schedule 1 and 1-A, what's next?", "What other deductions can I claim in 2026?", "I finished deductions and credits, what's next?"]
    elif target_stage == 5:
        summary_en = coach_intro_en + "**Your next step now:** open **Deductions, Credits & Payments** to verify mortgage/Schedule A, credits (CTC, EIC, 1095-A), Line 12f cash charity, and enter **Direct Deposit** if expecting a refund."
        coach_q_en = "💬 **Quick check:** do you have mortgage interest (`1098`), cash charity donations, or Marketplace insurance (`1095-A`)? Would you like to set up **Direct Deposit** for your refund?"
        action_en = {"tab": "deductions", "label": "Go to Step 5: Deductions & Payments"}
        followups_en = ["I finished deductions and credits, what's next?", "How can I legally lower my taxes?", "Should I sign in the app or in ink?"]
    else:
        outcome_en = (
            f"an estimated refund of **{_fmt_money(refund_val)}**" if refund_val > 0
            else f"a balance due of **{_fmt_money(owed_val)}**" if owed_val > 0
            else "a **$0.00 balance**"
        )
        summary_en = (
            coach_intro_en
            + f"**You're ready for the Final Step!** Your profile shows {outcome_en}. "
            "Open **Official IRS PDFs**, complete the 6-item **Pre-Export Checklist** (open **Line-by-Line Form 1040 Summary** to verify or copy values to **IRS Free File**), and generate your official PDF packet."
        )
        coach_q_en = "💬 **Before wrapping up:** would you like me to check your return for warnings before exporting, or scan for **legal tax-saving opportunities** on this profile?"
        action_en = {"tab": "export", "label": "Go to Step 6: Official IRS PDFs"}
        followups_en = ["What should I double-check before exporting?", "How can I legally lower my taxes?", "Should I sign in the app or in ink?"]

    return {
        "ok": True,
        "topic_id": "guided_coach",
        "title": f"Interactive Step-by-Step Guide — Step {target_stage} of 6 ({yr})",
        "summary": summary_en,
        "bullets": [
            p1, p2, p3, p4, p5, p6, coach_q_en,
            "🤝 **Remember:** anytime you're unsure about a field, a checkbox to tick, or what a term in the app means (like *Owner*, *EIN*, *PMI*, *Perm. disabled*, or *Third-Party Designee*), just ask me right here and I'll clarify it right away.",
        ],
        "source": f"Live RAM Interactive Coach ({yr}) — TaxPrep Local 100% Offline",
        "action": action_en,
        "followups": followups_en,
        "live_diagnostic": True,
        "meta": meta,
    }


_MATH_INTENT_RE = re.compile(
    r"\b("
    r"hacer una suma|hacer una resta|hacer una multiplicacion|hacer una division|problema matematico|"
    r"operacion matematica|resolver.*(?:suma|resta|multiplicacion|division|cuenta)|"
    r"ayudar a sumar|ayudame a sumar|ayudar a restar|ayudar a multiplicar|ayudar a dividir|"
    r"tienes calculadora|abrir calculadora|abrir la calculadora|usar la calculadora|necesito una calculadora|"
    r"do some math|basic math|help me add|help me subtract|help me multiply|help me divide|"
    r"open calculator|open the calculator|do you have a calculator|need a calculator"
    r")\b",
    re.IGNORECASE,
)

_SAFE_AST_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_SAFE_AST_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _safe_eval_arith(expr: str) -> Optional[float]:
    """Safely evaluate basic arithmetic (+, -, *, /, parentheses) via Python AST (never eval())."""
    if not expr or len(expr) > 80:
        return None
    if not re.fullmatch(r"[\d\.\+\-\*/\(\)\s]+", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return None

    def _walk(node: ast.AST, depth: int = 0) -> float:
        if depth > 12:
            raise ValueError("too deep")
        if isinstance(node, ast.Expression):
            return _walk(node.body, depth + 1)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_AST_UNARYOPS:
            return float(_SAFE_AST_UNARYOPS[type(node.op)](_walk(node.operand, depth + 1)))
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_AST_BINOPS:
            left = _walk(node.left, depth + 1)
            right = _walk(node.right, depth + 1)
            if isinstance(node.op, ast.Div) and abs(right) < 1e-12:
                raise ZeroDivisionError("division by zero")
            return float(_SAFE_AST_BINOPS[type(node.op)](left, right))
        raise ValueError("unsupported op")

    try:
        res = _walk(tree)
        if not (res == res) or abs(res) > 1e13:
            return None
        return res
    except ZeroDivisionError:
        return float("inf")
    except Exception:
        return None


def _fmt_calc_number(val: float) -> str:
    if abs(val - round(val)) < 1e-9:
        return f"{int(round(val)):,}"
    return f"{val:,.4f}".rstrip("0").rstrip(".")


def _try_handle_basic_math(
    q_raw: str,
    norm_q: str,
    yr: int,
    is_es: bool,
    meta: dict[str, Any],
) -> Optional[dict[str, Any]]:
    """Detect and safely solve basic arithmetic (+, -, *, /) or calculator requests and link to the built-in Calculator."""
    # Never hijack tax form codes, dates, SSNs, EINs, or tax simulation queries
    if re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{3}-\d{2}-\d{4}|\d{2}-\d{7})\b", norm_q):
        return None
    if re.search(r"\b(que pasa si|what if|simula|simulate|ira|hsa|hipoteca|mortgage|soltero|single|mfj|mfs|hoh|dependiente|hijo|child)\b", norm_q):
        return None

    work = q_raw.replace("×", "*").replace("÷", "/").replace("−", "-")
    work_norm = _normalize(work)
    work_clean = re.sub(r"(?<=\d),(?=\d{3}\b)", "", work_norm)
    work_clean = work_clean.replace("$", "")

    expr_candidate = ""
    m_spoken = re.search(
        r"\b(suma|sumar|add)\s+(\d+(?:\.\d+)?)\s+(?:y|mas|con|and|plus|\+)\s+(\d+(?:\.\d+)?)\b",
        work_clean,
    )
    if m_spoken:
        expr_candidate = f"{m_spoken.group(2)} + {m_spoken.group(3)}"
    if not expr_candidate:
        m_spoken = re.search(
            r"\b(resta|restar|subtract)\s+(\d+(?:\.\d+)?)\s+(?:menos|y|minus|-)\s+(\d+(?:\.\d+)?)\b",
            work_clean,
        )
        if m_spoken:
            expr_candidate = f"{m_spoken.group(2)} - {m_spoken.group(3)}"
    if not expr_candidate:
        m_spoken = re.search(
            r"\b(multiplica|multiplicar|multiply)\s+(\d+(?:\.\d+)?)\s+(?:por|x|\*|by|times)\s+(\d+(?:\.\d+)?)\b",
            work_clean,
        )
        if m_spoken:
            expr_candidate = f"{m_spoken.group(2)} * {m_spoken.group(3)}"
    if not expr_candidate:
        m_spoken = re.search(
            r"\b(divide|dividir)\s+(\d+(?:\.\d+)?)\s+(?:entre|por|/|by)\s+(\d+(?:\.\d+)?)\b",
            work_clean,
        )
        if m_spoken:
            expr_candidate = f"{m_spoken.group(2)} / {m_spoken.group(3)}"
    if not expr_candidate:
        m_inline_word = re.search(
            r"(?<!\d)(\d+(?:\.\d+)?)\s+(mas|menos|por|entre|x|plus|minus|times|divided by)\s+(\d+(?:\.\d+)?)(?!\d)",
            work_clean,
        )
        if m_inline_word and not re.search(r"\b(w-?2|109[589]|1040|4868|9465|8812|8962|2441|8863|8949|8995|4852|2106)\b", work_clean):
            op_map = {
                "mas": "+", "plus": "+",
                "menos": "-", "minus": "-",
                "por": "*", "x": "*", "times": "*",
                "entre": "/", "divided by": "/",
            }
            op_sym = op_map.get(m_inline_word.group(2), "")
            if op_sym:
                expr_candidate = f"{m_inline_word.group(1)} {op_sym} {m_inline_word.group(3)}"

    if not expr_candidate:
        sym_clean = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", " * ", work_clean)
        stripped_q = re.sub(r"[¿¡?!.,]", "", sym_clean).strip()
        stripped_q = re.sub(
            r"^(?:dime\s+)?(?:cuanto es|cuanto da|cuanto sale|calcula|calcular|resuelve|resolver|what is|what'?s|calculate|compute|solve)\s+",
            "",
            stripped_q,
        ).strip()
        has_irs_form = bool(re.search(r"\b(w-?2|109[589]|1040|4868|9465|8812|8962|2441|8863|8949|8995|4852|2106)\b", stripped_q))
        has_non_dash_op = bool(re.search(r"[\+\*/]", stripped_q))
        if (
            stripped_q
            and re.fullmatch(r"\(?\s*\d+(?:\.\d+)?(?:\s*[\+\-\*/]\s*\(?\s*\d+(?:\.\d+)?\s*\)?)+\s*\)?", stripped_q)
            and (has_non_dash_op or not has_irs_form)
        ):
            expr_candidate = stripped_q

    if expr_candidate:
        val = _safe_eval_arith(expr_candidate)
        if val is not None:
            display_expr = expr_candidate.replace("*", "×").replace("/", "÷")
            if val == float("inf"):
                return {
                    "ok": True,
                    "topic_id": "basic_math_calculator",
                    "title": "Calculadora Integrada de TaxPrep Local" if is_es else "TaxPrep Local Built-in Calculator",
                    "summary": (
                        f"No es posible dividir entre **0** en `{display_expr}`. Puedes abrir nuestra **Calculadora** integrada abajo para hacer cualquier otro cálculo."
                        if is_es
                        else f"Division by **0** is undefined in `{display_expr}`. You can open our built-in **Calculator** below for any other calculation."
                    ),
                    "bullets": [],
                    "source": f"Calculadora Integrada TaxPrep Local ({yr})",
                    "action": {"tool": "calculator", "label": "Abrir Calculadora" if is_es else "Open Calculator"},
                    "followups": (
                        ["¿Cómo uso la aplicación?", "Explica mi reembolso o saldo en este perfil"]
                        if is_es
                        else ["How do I use this app?", "Explain my refund or balance due in this profile"]
                    ),
                    "live_diagnostic": False,
                    "meta": meta,
                }
            res_fmt = _fmt_calc_number(val)
            return {
                "ok": True,
                "topic_id": "basic_math_calculator",
                "title": (
                    f"Resultado Rápido: {res_fmt}"
                    if is_es
                    else f"Quick Calculation: {res_fmt}"
                ),
                "summary": (
                    f"**¡Sí!** `{display_expr}` = **`{res_fmt}`**. Si necesitas seguir haciendo sumas, restas, multiplicaciones o divisiones mientras llenas tu 1040, pulsa el botón **Abrir Calculadora →** abajo."
                    if is_es
                    else f"**Yes!** `{display_expr}` = **`{res_fmt}`**. If you need to keep adding, subtracting, multiplying, or dividing while preparing Form 1040, click **Open Calculator →** below."
                ),
                "bullets": (
                    [
                        "**Calculadora Básica:** haz clic en **Abrir Calculadora →** abajo (o en **Herramientas → Calculadora Básica**) para tenerla flotando junto a tu formulario.",
                        "**Sumadora de Montos / Millaje 2026:** si necesitas sumar muchos recibos o calcular millas de negocio (`$0.725` ene–jun / `$0.76` jul–dic), también la tienes en el menú **Herramientas**.",
                    ]
                    if is_es
                    else [
                        "**Basic Calculator:** click **Open Calculator →** below (or **Tools → Basic Calculator**) to float it right next to your form.",
                        "**Amount / 2026 Mileage Adder:** for summing long receipt lists or 2026 business mileage (`$0.725` Jan–Jun / `$0.76` Jul–Dec), open it under **Tools**.",
                    ]
                ),
                "source": f"Calculadora Integrada TaxPrep Local ({yr})",
                "action": {"tool": "calculator", "label": "Abrir Calculadora" if is_es else "Open Calculator"},
                "followups": (
                    ["¿Cuál es la tarifa de millaje en 2026?", "Explica mi reembolso o saldo en este perfil"]
                    if is_es
                    else ["What is the 2026 IRS standard mileage rate?", "Explain my refund or balance due in this profile"]
                ),
                "live_diagnostic": False,
                "meta": meta,
            }

    if _MATH_INTENT_RE.search(norm_q):
        return {
            "ok": True,
            "topic_id": "basic_math_calculator",
            "title": (
                "Calculadora Integrada de TaxPrep Local"
                if is_es
                else "TaxPrep Local Built-in Calculator"
            ),
            "summary": (
                "**¡Sí, con mucho gusto!** Puedes escribir la operación directo aquí (por ejemplo: **`1,250 + 430`**, **`52545 - 16100`** o **`350 x 12`**) o abrir nuestra **Calculadora** integrada con el botón de abajo para hacer tus cuentas con comodidad."
                if is_es
                else "**Yes, gladly!** You can type any calculation right here (for example: **`1,250 + 430`**, **`52545 - 16100`**, or **`350 x 12`**) or click the button below to open our built-in floating **Calculator**."
            ),
            "bullets": (
                [
                    "Pulsa **Abrir Calculadora →** abajo para abrir la calculadora flotante sin perder tus datos.",
                    "Para sumar listas largas de recibos o calcular millas de negocio 2026 (`$0.725` / `$0.76`), también tienes la **Sumadora de Montos / Millas** en el menú **Herramientas**.",
                ]
                if is_es
                else [
                    "Click **Open Calculator →** below to open the floating calculator right beside your form.",
                    "For summing long lists of receipts or 2026 business miles (`$0.725` / `$0.76`), you also have the **Amount / Mileage Adder** under **Tools**.",
                ]
            ),
            "source": f"Calculadora Integrada TaxPrep Local ({yr})",
            "action": {"tool": "calculator", "label": "Abrir Calculadora" if is_es else "Open Calculator"},
            "followups": (
                ["¿Cuánto es 1250 + 430?", "¿Cuál es la tarifa de millaje en 2026?"]
                if is_es
                else ["What is 1250 + 430?", "What is the 2026 IRS standard mileage rate?"]
            ),
            "live_diagnostic": False,
            "meta": meta,
        }

    return None


def _format_kb_response(entry: dict[str, Any], is_es: bool, meta: dict[str, Any]) -> dict[str, Any]:
    action_out = None
    if entry.get("action"):
        act = entry["action"]
        action_out = {k: v for k, v in act.items() if k not in ("label_en", "label_es")}
        action_out["label"] = act.get("label_es" if is_es else "label_en") or ""
    return {
        "ok": True,
        "topic_id": entry["id"],
        "title": entry["title_es"] if is_es else entry["title_en"],
        "summary": entry["summary_es"] if is_es else entry["summary_en"],
        "bullets": list(entry["details_es"] if is_es else entry["details_en"]),
        "source": entry["source_es"] if is_es else entry["source_en"],
        "action": action_out,
        "followups": list(entry["followups_es"] if is_es else entry["followups_en"]),
        "live_diagnostic": False,
        "meta": meta,
    }
