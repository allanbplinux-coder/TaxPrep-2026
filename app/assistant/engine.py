"""Local offline IRS AI Assistant engine (SQLite FTS5 BM25 + live Form 1040 diagnostics).

Design invariants:
- 100% offline, zero external dependencies, lazy-loaded (0 MB RAM until first use).
- Reads dollar amounts/caps dynamically from ``get_tax_rules(tax_year)``.
- Live profile diagnostics run strictly in RAM and NEVER emit SSNs, EINs,
  bank routing/account numbers, or street addresses.
"""
from __future__ import annotations

import difflib
import re
import sqlite3
import threading
import unicodedata
from typing import TYPE_CHECKING, Any, Optional

from app.assistant.knowledge_base import KNOWLEDGE_ENTRIES, SYNONYM_GROUPS, build_rule_vars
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
}

_STATE_RETURN_RE = re.compile(
    r"\b(california|new york|texas|florida|illinois|georgia|new jersey|virginia|pennsylvania|ohio|massachusetts|"
    r"planilla estatal|impuesto estatal de|state tax return|state income tax return|hacienda|formulario 482|form 482|"
    r"1120|1065|s-corp|c-corp|corporation return|corporate tax)\b",
    re.IGNORECASE,
)

_GREETING_RE = re.compile(
    r"^[¿¡\s]*(hi|hello|hey|hola|buenos dias|buenas tardes|buenas noches|saludos|help|ayuda|que puedes hacer|what can you do)\s*[!?.]*\s*$",
    re.IGNORECASE,
)

_PERSONAL_RE = re.compile(
    r"\b(i owe|why am i|why did i|why do i|why didn'?t i|why don'?t i|did or didn'?t i|"
    r"my refund|my tax|my taxes|my return|my profile|my deduction|my deductions|my credit|my credits|my eic|my ctc|my actc|my tips|my overtime|my salt|my schedule|my form 8962|my 1095-a|"
    r"this profile|this return|in my case|for my profile|"
    r"en mi caso|para mi perfil|mi perfil|este perfil|mi declaracion|mi reembolso|mi impuesto|mi impuestos|mi calculo|mi deduccion|mis deducciones|mi credito|mis creditos|mi eic|mi ctc|mi actc|mi schedule|mi form 8962|mi 1095-a|mi saldo|"
    r"por que debo|por que no califico|por que no califique|por que califique|califique o no califique|por que me salio|cuanto me toca|cuanto me van|"
    r"explica mi|explicame mi|revisa mi|revisa mis|compara mi|resumen de mi|revisar antes|que me falta|faltante|"
    r"explain my|summarize my|compare my|check my|double-check|before exporting)\b",
    re.IGNORECASE,
)

_FOLLOWUP_RE = re.compile(
    r"^[¿¡\s]*(and |y |what about |que hay de |y en mi caso|en mi caso|in my case|for my profile|para mi perfil|"
    r"explain more|explica mas|mas detalles|more details|cuanto es el limite|what is the limit|how do i enter|"
    r"como lo ingreso|donde lo pongo|where do i enter|y si soy)\b",
    re.IGNORECASE,
)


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
        }
        for phrase, tids in phrase_boosts.items():
            if phrase in norm_q:
                boost = 35.0 if len(tids) == 1 else 14.0
                for tid in tids:
                    scores[tid] = scores.get(tid, 0.0) + boost

        # Co-occurrence boost: comparing W-2 / employee vs. 1099 / contractor in the same query
        if re.search(r"\b(w-?2|empleado|employee)\b", norm_q) and re.search(r"\b(1099|contratista|contractor)\b", norm_q):
            scores["flsa_w2_vs_1099_classification"] = scores.get("flsa_w2_vs_1099_classification", 0.0) + 35.0

        # 2) Expand query with bilingual synonyms + fuzzy typo correction
        expanded_terms: list[str] = []
        seen_terms: set[str] = set()

        def _add_term(term: str) -> None:
            for sub in _tokenize(term):
                if len(sub) >= 2 and sub not in _STOPWORDS and sub not in seen_terms:
                    seen_terms.add(sub)
                    expanded_terms.append(sub)

        for tok in content_tokens:
            _add_term(tok)
            if tok in self.synonym_map:
                for syn in self.synonym_map[tok]:
                    _add_term(syn)
            elif len(tok) >= 6 and tok not in self.vocab:
                # Fuzzy typo repair for 6+ char words (avoids 5-char collisions like "vendo" -> "venmo")
                close = difflib.get_close_matches(tok, self.vocab_list, n=2, cutoff=0.80)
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
                "¿Cómo funciona el cifrado de la Bóveda?",
                "¿Qué significa la casilla 12 código TP y TT del W-2?",
                "¿Qué debo revisar antes de exportar?",
                "¿Cómo hago un respaldo portátil .zip?",
            ],
            "personal": [
                "¿Cuáles son los 5 estados civiles federales?",
                "¿Quién califica como dependiente?",
                "Explica el Crédito por Hijos (Schedule 8812)",
                "Explica el resumen de mi declaración actual",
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
            "How does Vault encryption work?",
            "What do W-2 Box 12 codes TP and TT mean?",
            "What should I double-check before exporting?",
            "How do I back up my data (.zip)?",
        ],
        "personal": [
            "Explain the 5 federal filing statuses",
            "Who qualifies as a dependent?",
            "Explain Child Tax Credit (Schedule 8812)",
            "Explain my refund or balance due in this profile",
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
    if re.search(r"\b(before exporting|double-check|revisar antes|que me falta|faltante|checklist|audit|errores|warnings|alertas)\b", norm_q):
        return "pre_export_check"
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
    if re.search(r"\b(refund|reembolso|owed|debo|pagar|summary|resumen|calculo|calculation|tax rate|tasa|impuesto|return|declaracion|perfil|profile)\b", norm_q):
        return "summary_refund"

    # Inherit from prior conversation topic on short follow-ups ("¿y en mi caso?")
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
    return topic_to_diag.get(inherited_topic)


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
                "source": f"Cálculo en vivo RAM ({yr}) + Instrucciones IRS Schedule 1-A (Línea 44 -> Form 1040 Línea 13a)",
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
            "source": f"Live RAM Calculation ({yr}) + IRS Schedule 1-A Instructions (Line 44 -> Form 1040 Line 13a)",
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
        if is_es:
            summary = f"Schedule 8812 otorga **{_fmt_money(calc.line_19_ctc_odc)}** no reembolsable (Línea 19) y **{_fmt_money(calc.line_28_actc)}** reembolsable ACTC (Línea 28) — total **{_fmt_money(calc.line_19_ctc_odc + calc.line_28_actc)}**."
            bullets = [
                f"Dependientes registrados: {len(calc.dependent_summary)} ({ctc_cnt} califican a CTC <17 con SSN válido, {odc_cnt} califican a ODC de $500).",
                f"Crédito bruto antes de reducción: {_fmt_money(s8.line_8_total_gross)} | Reducción por MAGI alto: {_fmt_money(s8.line_11_reduction)}.",
                f"Crédito neto no reembolsable aplicado contra el impuesto (Línea 19): {_fmt_money(calc.line_19_ctc_odc)}.",
                f"Crédito Adicional Reembolsable por Hijos — ACTC (Línea 28): {_fmt_money(calc.line_28_actc)}.",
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
            f"Initial credit before phaseout: {_fmt_money(s8.line_8_total_gross)} | MAGI phaseout reduction: {_fmt_money(s8.line_11_reduction)}.",
            f"Nonrefundable credit applied to tax (Line 19): {_fmt_money(calc.line_19_ctc_odc)}.",
            f"Refundable Additional Child Tax Credit — ACTC (Line 28): {_fmt_money(calc.line_28_actc)}.",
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
            f"Perfil ({yr}): {fs_lbl} | Ingreso Total (Línea 9): {_fmt_money(calc.line_9_total_income)} -> AGI (Línea 11b): {_fmt_money(calc.line_11b_agi)}.",
            f"Deducciones totales (Línea 14): {_fmt_money(calc.line_14_total_deductions)} ({'Schedule A detallada' if calc.std_ded_detail.is_itemizing else 'Deducción Estándar'}: {_fmt_money(calc.line_12e_deduction)} + Schedule 1-A: {_fmt_money(calc.line_13a_sch1a_deductions)} + Caridad 12f: {_fmt_money(calc.line_12f_non_itemizer_charity)} + QBI 13b: {_fmt_money(calc.line_13b_qbi_deduction)}).",
            f"Ingreso Tributable (Línea 15): {_fmt_money(calc.line_15_taxable_income)} -> Impuesto Total (Línea 24a): {_fmt_money(calc.line_24a_total_tax)} (Tasa efectiva: {calc.effective_tax_rate_pct:.2f} %, Tramo marginal: {calc.marginal_tax_bracket_pct:.0f} %).",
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
            "action": {"tab": "inspector", "label": "Abrir Inspector 1040"},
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
        f"Profile ({yr}): {fs_lbl} | Total Income (Line 9): {_fmt_money(calc.line_9_total_income)} -> AGI (Line 11b): {_fmt_money(calc.line_11b_agi)}.",
        f"Total Deductions (Line 14): {_fmt_money(calc.line_14_total_deductions)} ({'Schedule A Itemized' if calc.std_ded_detail.is_itemizing else 'Standard Deduction'}: {_fmt_money(calc.line_12e_deduction)} + Schedule 1-A: {_fmt_money(calc.line_13a_sch1a_deductions)} + Charity 12f: {_fmt_money(calc.line_12f_non_itemizer_charity)} + QBI 13b: {_fmt_money(calc.line_13b_qbi_deduction)}).",
        f"Taxable Income (Line 15): {_fmt_money(calc.line_15_taxable_income)} -> Total Tax (Line 24a): {_fmt_money(calc.line_24a_total_tax)} (Effective rate: {calc.effective_tax_rate_pct:.2f}%, Marginal bracket: {calc.marginal_tax_bracket_pct:.0f}%).",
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
        "action": {"tab": "inspector", "label": "Open 1040 Line Inspector"},
        "followups": ["Compare my Standard vs. Schedule A deduction", "Check my Schedule 1-A deductions in this profile", "What should I double-check before exporting?"],
        "live_diagnostic": True,
    }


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
    """Answer an IRS Federal 1040, live profile, or TaxPrep Local usage question 100% offline."""
    q_raw = str(question or "").strip()
    is_es = str(lang or "en").lower().startswith("es")
    yr = int((active_input.tax_year if active_input else tax_year) or 2026)
    meta = get_assistant_meta(yr, lang)

    if not q_raw:
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": "Asistente IA Local de TaxPrep" if is_es else "TaxPrep Local AI Assistant",
            "summary": (
                f"Pregúntame cualquier duda sobre el Form 1040 ({yr}), reglas oficiales del IRS, tus cálculos actuales en memoria o cómo usar TaxPrep Local."
                if is_es
                else f"Ask me anything about {yr} Form 1040, official IRS rules, your live return calculations in RAM, or how to use TaxPrep Local."
            ),
            "bullets": [],
            "source": f"TaxPrep Local Offline AI ({yr})",
            "action": None,
            "followups": get_assistant_suggestions(yr, lang),
            "live_diagnostic": False,
            "meta": meta,
        }

    norm_q = _normalize(q_raw)

    # 1) Friendly greeting
    if _GREETING_RE.match(norm_q):
        return {
            "ok": True,
            "topic_id": "welcome",
            "title": "¡Hola! Soy tu Asistente Local de TaxPrep" if is_es else "Hi! I'm your TaxPrep Local Assistant",
            "summary": (
                f"Trabajo 100 % offline en tu computadora con las reglas federales del IRS ({yr}) y puedo explicar tus cálculos en vivo sin exponer tu SSN."
                if is_es
                else f"I run 100% offline on your computer using {yr} IRS federal rules and can explain your live return calculations without exposing your SSN."
            ),
            "bullets": (
                [
                    "Pregúntame sobre el Form 1040, Schedule 1-A (propinas, horas extra, auto, Senior), SALT en Schedule A, EIC, CTC/8812, 1095-A/8962, W-2, 1099, W-4, 1040-ES, 4868 y 9465.",
                    "Pregúntame sobre tu perfil actual: 'Explica mi reembolso', '¿Por qué no califico para EIC?' o '¿Qué debo revisar antes de exportar?'.",
                    "Pregúntame sobre la app: Bóveda cifrada, respaldos .zip, TextoDocx o bloqueo por contraseña.",
                ]
                if is_es
                else [
                    "Ask about Form 1040, Schedule 1-A (tips, overtime, car loan, Senior), Schedule A SALT, EIC, CTC/8812, 1095-A/8962, W-2, 1099, W-4, 1040-ES, 4868, and 9465.",
                    "Ask about your open return: 'Explain my refund', 'Why didn't I qualify for EIC?', or 'What should I double-check before exporting?'.",
                    "Ask about the app: Encrypted Vault, .zip backups, TextoDocx, or password lock.",
                ]
            ),
            "source": f"TaxPrep Local Offline AI ({yr})",
            "action": None,
            "followups": get_assistant_suggestions(yr, lang),
            "live_diagnostic": False,
            "meta": meta,
        }

    # Check prior topic from RAM conversation history for short follow-ups
    prev_topic = ""
    if isinstance(history, list):
        for turn in reversed(history[-6:]):
            if isinstance(turn, dict) and turn.get("topic_id") and turn["topic_id"] not in ("welcome", "out_of_scope", "no_match"):
                prev_topic = str(turn["topic_id"])
                break

    # 2) Out-of-scope guard for individual state/territorial/corporate tax returns (unless asking about SALT, PR § 933, community property, multi-state 1040, or age of majority)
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

    # 3) Live 1040 profile diagnostic when the user asks about their own open profile
    is_personal = bool(_PERSONAL_RE.search(norm_q))
    is_followup = bool(_FOLLOWUP_RE.search(norm_q)) and len(norm_q) <= 65
    if active_input is not None and active_calc is not None and is_personal:
        diag_kind = _detect_diagnostic_kind(norm_q, inherited_topic=prev_topic if is_followup else "")
        if diag_kind:
            diag = _build_live_diagnostic(
                diag_kind,
                active_input,
                active_calc,
                get_tax_rules(yr),
                lang,
                vault_docs=vault_docs,
            )
            diag["ok"] = True
            diag["meta"] = meta
            return diag

    # 4) Hybrid FTS5 + Synonym + Fuzzy Knowledge Base Search
    idx = _get_index(yr)
    hits = idx.search(q_raw, limit=3)

    # If user asked a short follow-up with weak direct hits, stay on previous topic
    if (not hits or hits[0][1] < 2.2) and is_followup and prev_topic in idx.entries:
        entry = idx.entries[prev_topic]
        return _format_kb_response(entry, is_es, meta)

    # Strong primary match -> answer directly (unless two topics are nearly tied at low confidence)
    if hits and hits[0][1] >= 2.6:
        top_id, top_sc = hits[0]
        second_sc = hits[1][1] if len(hits) > 1 else 0.0
        if top_sc >= 5.5 or len(hits) == 1 or top_sc >= second_sc * 1.15:
            entry = idx.entries[top_id]
            resp = _format_kb_response(entry, is_es, meta)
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
            if len(ranked_recovery) > 1 and second_sc >= 1.2:
                rel = idx.entries[ranked_recovery[1][0]]
                resp["related_title"] = rel["title_es"] if is_es else rel["title_en"]
                resp["related_query"] = _topic_as_question(rel, is_es)
            return resp

        # Level 2 Recovery: Ambiguous / moderate similarity -> ask "Did you mean...?" with clickable rephrased questions
        plausible = [(tid, sc) for tid, sc in ranked_recovery if sc >= 0.8]
        if plausible:
            rephrased_chips = [_topic_as_question(idx.entries[tid], is_es) for tid, _ in plausible[:3]]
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
                        "Consejo: incluir el formulario (`W-2`, `1099`, `1098`, `1095-A`, `4868`) o el concepto (`propinas`, `SALT`, `dependientes`, `oficina en casa`, `custodia`) mejora la precisión al instante."
                    ]
                    if is_es
                    else [
                        "Tip: including a form number (`W-2`, `1099`, `1098`, `1095-A`, `4868`) or key concept (`tips`, `SALT`, `dependents`, `home office`, `custody`) gives an instant exact match."
                    ]
                ),
                "source": f"TaxPrep Local Offline AI ({yr}) — Smart Clarification",
                "action": None,
                "followups": rephrased_chips,
                "live_diagnostic": False,
                "meta": meta,
            }

    # Level 3 Recovery: Completely vague / unmatched -> friendly rephrasing guide + main category chips
    return {
        "ok": True,
        "topic_id": "no_match",
        "title": "Replantea tu pregunta para ayudarte mejor" if is_es else "Try rephrasing your question",
        "summary": (
            "No encontré relación con mi base verificada del IRS (Form 1040) ni de TaxPrep Local. Para evitar inventar leyes fiscales, intenta preguntar de otra forma:"
            if is_es
            else "I couldn't match this to my verified IRS (Form 1040) or TaxPrep Local knowledge base. To avoid guessing tax law, try rephrasing your question:"
        ),
        "bullets": (
            [
                "Menciona el formulario o concepto federal (ej.: `W-2`, `1099-NEC`, `1098`, `1095-A`, `propinas`, `SALT`, `dependientes`, `custodia`, `oficina en casa`, `becas` o `respaldo .zip`).",
                "Para revisar tu declaración abierta en memoria RAM, escribe por ejemplo: `Explica mi reembolso` o `¿Qué debo revisar antes de exportar?`.",
            ]
            if is_es
            else [
                "Include a federal form or topic (e.g., `W-2`, `1099-NEC`, `1098`, `1095-A`, `tips`, `SALT`, `dependents`, `custody`, `home office`, `scholarships`, or `.zip backup`).",
                "To inspect your open return in RAM, try: `Explain my refund` or `What should I double-check before exporting?`.",
            ]
        ),
        "source": f"TaxPrep Local Offline AI ({yr}) — Zero-Hallucination Guard",
        "action": None,
        "followups": (
            [
                "Explica mi reembolso o saldo en este perfil",
                f"¿Cuál es la Deducción Estándar y el límite SALT en {yr}?",
                "¿Quién califica como dependiente?",
                "¿Cómo funciona el cifrado de la Bóveda y respaldos .zip?",
            ]
            if is_es
            else [
                "Explain my refund or balance due in this profile",
                f"What are the {yr} Standard Deduction and SALT caps?",
                "Who qualifies as a dependent?",
                "How do Vault encryption and .zip backups work?",
            ]
        ),
        "live_diagnostic": False,
        "meta": meta,
    }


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
