/* Bilingual Step-by-Step Guide & 2026 Form 1040 FAQ Data (All 5 Filing Statuses) */
window.HELP_CONTENT = {
  guideSteps: [
    {
      step: 1,
      tab: "new_profile",
      icon: "🆕",
      en: {
        title: "Create or Select a Return Profile",
        whatToEnter: "Before attaching PDFs or entering data, click '+ New Profile' in the top-left sidebar (or pick an existing one from the dropdown). Set a clear Profile Name, choose the Tax Year (2026 Official or 2027 Provisional), and select your Filing Status (Single, MFJ, MFS, HOH, or QSS). If you ever remove a profile with '🗑️ Delete', it asks confirmation first.",
        autoDoes: "Creates a completely isolated, AES-256-GCM encrypted workspace for that taxpayer — keeping Form 1040 data, Vault PDFs, Quick Notes, TextoDocx drafts, Amount Adder, and Missing Docs strictly separated per profile so switching people never mixes documents. Deleting a profile wipes its Vault folder and compacts SQLite (VACUUM) leaving zero trace.",
      },
      es: {
        title: "Crear o Seleccionar Perfil de Declaración",
        whatToEnter: "Antes de adjuntar PDFs o entrar datos, pulsa '+ Nuevo perfil' en la esquina superior izquierda (o elige uno existente en el desplegable). Escribe el Nombre del perfil, elige el Año Fiscal (2026 Oficial o 2027 Provisional) y selecciona el Estado Civil (Single, MFJ, MFS, HOH o QSS). Si luego usas '🗑️ Eliminar', pedirá confirmación antes de borrar.",
        autoDoes: "Crea un espacio 100% aislado y cifrado automáticamente con AES-256-GCM para esa persona: sus datos del 1040, PDFs en Bóveda, Notas Rápidas, borradores de TextoDocx, Sumador y Lista de Pendientes quedan separados por perfil sin mezclarse nunca. Al eliminar un perfil, se borra su carpeta y se compacta SQLite (VACUUM) sin dejar rastro.",
      },
    },
    {
      step: 2,
      tab: "vault",
      icon: "📁",
      en: {
        title: "Encrypted Documents Vault & Reference PDF Viewer",
        whatToEnter: "Click '+ Attach PDF' to store your W-2, 1098 (Mortgage), 1098-VLI (Vehicle Loan), 1095-A/B/C (Health), 1099-INT/DIV/R/NEC/MISC/K/G/SA/DA, 1098-E/T, W-2G, 1099-B, or SSA-1099 PDFs locally—all 20 supported IRS forms are auto-detected automatically (even when selecting multiple files or PDFs with cover letters), and any OTHER scan can be re-tagged right on its card.",
        autoDoes: "Encrypts every stored PDF on disk with AES-256-GCM (Windows DPAPI) strictly isolated per profile. Clicking '👁️ View PDF' decrypts strictly in RAM and opens Side-by-Side with Highlight/Select active by default (plus Hand mode, Floating, Resizable, Fullscreen ⛶, Save to PC, and safe delete confirmation).",
      },
      es: {
        title: "Bóveda Cifrada de Documentos y Visor PDF",
        whatToEnter: "Pulsa '+ Adjuntar PDF' para guardar tus PDFs de W-2, 1098, 1098-VLI, 1095-A/B/C, 1099-INT/DIV/R/NEC/MISC/K/G/SA/DA, 1098-E/T, W-2G, 1099-B o SSA-1099: las 20 formas compatibles se autodetectan automáticamente (incluso al seleccionar varios archivos o con carta de portada), y cualquier archivo OTHER puede reclasificarse directo en su tarjeta.",
        autoDoes: "Cifra cada PDF en disco automáticamente con AES-256-GCM (Windows DPAPI) separado por perfil. Al pulsar '👁️ Ver PDF', se descifra solo en memoria RAM y se abre Lado a Lado con Sombrear activo por defecto (o cambia a manita, Flotante, redimensionable, Pantalla Completa ⛶, Guardar en PC y confirmación antes de quitar).",
      },
    },
    {
      step: 3,
      tab: "personal",
      icon: "👤",
      en: {
        title: "Personal Information, SSN Privacy & Dependents",
        whatToEnter: "Confirm your Tax Year, Filing Status, and IRS Rounding Mode, then enter names (including optional Maternal Second Last Name), SSN, Date of Birth, occupation, phone, mailing address, and dependents (including citizenship/SSN status and months lived in the U.S.).",
        autoDoes: "All personal data and SSNs are encrypted automatically with AES-256-GCM. SSNs start hidden with an individual 👁️ toggle, Spouse fields auto-hide for Single/HOH/QSS, and dependent rules feed Schedule 8812 (CTC $2,200 / ODC $500) and Schedule EIC.",
      },
      es: {
        title: "Datos Personales, Privacidad SSN y Dependientes",
        whatToEnter: "Confirma Año Fiscal, Estado Civil y Redondeo IRS; luego ingresa nombre, Apellido Paterno y Materno opcional, SSN, fecha de nacimiento, ocupación, teléfono, dirección postal y dependientes (incluyendo ciudadanía/SSN y meses vividos en EE. UU.).",
        autoDoes: "Todos los datos personales y SSN se cifran automáticamente con AES-256-GCM. Los SSN inician ocultos con ojo 👁️ individual, el cónyuge se oculta automáticamente en Single/HOH/QSS y las reglas de dependientes alimentan Schedule 8812 (CTC $2,200 / ODC $500) y Schedule EIC.",
      },
    },
    {
      step: 4,
      tab: "income",
      icon: "💵",
      en: {
        title: "Income, Schedule B, Schedule C Business & Form 1099-B (Schedule D)",
        whatToEnter: "Click '👁️ View PDF' on any card to open your attached W-2/1098/1095-A/1099 in the floating viewer while typing, or enter forms in priority order: W-2 (wages, tips TP, overtime TT), Form 1098 mortgage/escrow, Form 1098-VLI car loan, Form 1095-A monthly Marketplace rows ('Copy Jan → All 12 mo'), 1099-NEC/MISC/K, Schedule C business receipts & expenses (plus Home Office), Form 1099-B stock/crypto sales & carryovers, 1099-INT/DIV (with Schedule B Part III foreign-account checkboxes), 1099-R, and SSA-1099.",
        autoDoes: "Computes Form 1040 lines 1a–9, Schedule A mortgage/SALT, Schedule B interest/dividends, Schedule C net profit (50% meals cap), Schedule SE 15.3% tax, Form 8949 & Schedule D capital gains/carryovers (wash sales & -$3,000 / -$1,500 MFS cap), Schedule 1-A vehicle interest, and Form 8962. Every 'Remove' button asks confirmation first.",
      },
      es: {
        title: "Ingresos, Schedule B, Negocio Schedule C y 1099-B (Schedule D)",
        whatToEnter: "Pulsa '👁️ Ver PDF' en cualquier tarjeta para abrir tu W-2/1098/1095-A/1099 en el visor flotante mientras escribes, o ingresa en orden común: W-2 (salarios, propinas TP, horas extra TT), Form 1098 (hipoteca/predial), Form 1098-VLI (auto), Form 1095-A mensual ('Copiar Ene → 12 meses'), 1099-NEC/MISC/K, Schedule C (incl. Oficina en Casa), ventas 1099-B/cripto y pérdidas arrastradas, 1099-INT/DIV (con casillas de cuentas extranjeras para Schedule B Parte III), 1099-R y Seguro Social.",
        autoDoes: "Calcula líneas 1a–9 del 1040, Schedule A, Schedule B, ganancia neta Schedule C (comidas 50%), impuesto 15.3% Schedule SE, Form 8949 y Schedule D (wash sales, arrastres y tope -$3,000 / -$1,500 MFS), Schedule 1-A y Form 8962. Todos los botones 'Quitar' piden confirmación antes de borrar.",
      },
    },
    {
      step: 5,
      tab: "sch1_1a",
      icon: "✨",
      en: {
        title: "Schedule 1 & Schedule 1-A (Tips, Overtime, Car Loan & Seniors)",
        whatToEnter: "Enter Schedule 1 Part I items (unemployment, Schedule E rental/partnership, Schedule F farm, gambling, canceled debt) and Part II adjustments (educator up to $300, HSA, SEP/SIMPLE & SE health insurance, Traditional IRA, student loan interest), and confirm vehicle details (17-char VIN).",
        autoDoes: "Applies 2026/2027 Schedule 1-A deductions automatically with MAGI phaseouts: Tips (up to $25,000), Overtime (up to $12,500 / $25,000 MFJ), U.S.-assembled Car Loan Interest (up to $10,000), and Seniors 65+ Bonus ($6,000 / $12,000 MFJ), feeding Form 1040 Lines 8, 10, and 13a.",
      },
      es: {
        title: "Schedule 1 y Schedule 1-A (Propinas, Horas Extra, Auto y Seniors)",
        whatToEnter: "Agrega partidas del Schedule 1 Parte I (desempleo, rentas/sociedades Sch E, granja Sch F, premios/juego, deuda cancelada) y ajustes Parte II (educador hasta $300, HSA, retiro/seguro médico cuenta propia, IRA tradicional e interés estudiantil), y verifica el VIN de 17 caracteres de tu vehículo.",
        autoDoes: "Aplica automáticamente las deducciones Schedule 1-A según el año fiscal y límites MAGI: Propinas (hasta $25,000), Horas Extra ($12,500 / $25,000 MFJ), Interés Auto ensamblado en EE.UU. ($10,000) y Bono Seniors 65+ ($6,000 / $12,000 MFJ), actualizando las líneas 8, 10 y 13a.",
      },
    },
    {
      step: 6,
      tab: "deductions",
      icon: "🧾",
      en: {
        title: "Deductions (Standard vs. Sch A), Credits, Payments & Signatures",
        whatToEnter: "Choose Auto-Compare or Force Schedule A (medical, SALT, non-1098 interest, cash/non-cash charity), enter Line 12f cash charity ($1k/$2k non-itemizers), tax credits, estimated payments made, Direct Deposit bank routing/account, optional Third-Party Designee, and draw or type signatures with Date.",
        autoDoes: "Compares Standard vs. Schedule A live (enforcing the $40.4k SALT cap, 0.5% AGI charity floor, and 2/37 top-bracket limit), calculates Schedule 8812 (CTC/ACTC/ODC) and EIC ($12,200 investment limit), detects Excess Social Security withheld (>$11,439 across 2+ jobs), and saves signatures ready for Form 1040 & W-4 PDFs.",
      },
      es: {
        title: "Deducciones (Estándar vs. Sch A), Créditos, Pagos y Firmas",
        whatToEnter: "Usa comparación automática o fuerza Schedule A (médicos, SALT, caridad), agrega donativos en efectivo Línea 12f ($1k/$2k sin detallar), créditos, pagos estimados ya hechos, banco para depósito directo, autorizado opcional y dibuja o escribe tus firmas con Fecha ('Hoy').",
        autoDoes: "Compara en vivo Estándar vs. Schedule A (tope SALT $40.4k, piso 0.5% caridad y límite 2/37), calcula Schedule 8812 (CTC/ACTC/ODC) y EIC (límite inversión $12,200), detecta exceso de Seguro Social retenido (> $11,439 en 2+ empleos) y prepara firmas para los PDFs.",
      },
    },
    {
      step: 7,
      tab: "inspector",
      icon: "📊",
      en: {
        title: "10-Tab Line Summary, Rates & Red Balance-Due IRS Options",
        whatToEnter: "Review every calculated line fully translated in EN or ES across Form 1040, Schedule A, Schedule C, Schedule D, Schedule SE, Schedules 1, 1-A, 2, 3, and Form 8962 (1095-A), plus your Effective & Marginal tax rates and IRS.gov quick links. If the top-right box turns red (Amount You Owe), click 'Can't pay in full? IRS options →'.",
        autoDoes: "Surfaces IRS alerts and 2027 provisional-year warnings, and opens the Balance-Due Options Modal explaining the 180-day Short-Term plan ($0 setup fee), Form 9465 Monthly Installment Plans (Online OPA vs. paper mail), and why Form 4868 only extends filing—not payment.",
      },
      es: {
        title: "Resumen Completo (10 Pestañas), Tasas y Guía Roja de Saldo a Pagar",
        whatToEnter: "Revisa cada línea calculada (100% en Español o Inglés) en Form 1040, Schedule A, Schedule C, Schedule D, Schedule SE, Schedules 1, 1-A, 2, 3 y Form 8962 (1095-A), junto con tus tasas efectiva y marginal y enlaces a IRS.gov. Si el cuadro superior derecho sale rojo, pulsa '¿No puedes pagar todo? Opciones IRS →'.",
        autoDoes: "Muestra alertas fiscales y avisos del año provisional 2027, y abre la guía de Opciones del IRS con el plan corto de 180 días ($0 costo de apertura), Plan de Pagos Mensuales Form 9465 (en línea OPA o correo) y la diferencia clave frente a la prórroga Form 4868.",
      },
    },
    {
      step: 8,
      tab: "w4_es",
      icon: "🗓️",
      en: {
        title: "W-4, 1040-ES & Extensions / Payment Plan (Form 4868 & Form 9465)",
        whatToEnter: "Enter W-4 job wages/pay periods or prior-year safe-harbor inputs for 1040-ES quarterly vouchers, OR scroll down to enter Form 4868 payment (Line 7) for an Oct 15 filing extension and Form 9465 monthly plan details (initial payment, proposed monthly amount, due day 1–28, optional Direct Debit routing/account & low-income waiver).",
        autoDoes: "Translates all W-4 / 1040-ES / 4868 / 9465 summaries dynamically for 2026 or 2027, calculates 72-month minimum payments and Online OPA eligibility (≤$50,000), and exports filled official IRS Form W-4, 1040-ES, 4868, and 9465 PDFs right from each card.",
      },
      es: {
        title: "Planificador W-4, 1040-ES, Prórroga (4868) y Plan de Pagos (9465)",
        whatToEnter: "Ingresa salarios/periodos para W-4 o datos del año previo para vouchers trimestrales 1040-ES, o baja para llenar Form 4868 (abono Línea 7 para prórroga al 15 oct) y Form 9465 (pago inicial, cuota mensual, día de cobro 1–28, débito directo bancario opcional y exención de bajo ingreso).",
        autoDoes: "Muestra todos los resultados en Español o Inglés según el año fiscal (2026/2027), calcula el mínimo sugerido a 72 meses y elegibilidad Online OPA (≤$50,000), y te permite exportar los PDFs oficiales llenos de W-4, 1040-ES, 4868 y 9465 directamente.",
      },
    },
    {
      step: 9,
      tab: "export",
      icon: "🖨️",
      en: {
        title: "Pre-Export Checklist, Official IRS PDFs (All Schedules) & Waiver",
        whatToEnter: "Check the Pre-Export Readiness Checklist at the top: when it reaches 6/6 Ready, the Complete 2026 Federal Return Packet card turns green. Click '💾 Save Complete Packet' (shows the mandatory free-assistance notice first, then saves to your PC & encrypted Vault without launching a browser) or '👁️ View Complete Packet' to inspect it in the built-in Floating/Fullscreen viewer. Official IRS Links (Free File / IP PIN) and the Bilingual Liability Waiver sit right below.",
        autoDoes: "Merges and flattens Form 1040 + all applicable schedules (1, 1-A, 2, 3, 3-A, A, B, C, D, 8949, SE, 8812, EIC, 8962) in official IRS sequence without watermarks or broken browser widgets, stamps both last names, SSNs, VINs & checkboxes, keeps an encrypted copy in Vault, and generates the 2-page EN+ES Liability Waiver.",
      },
      es: {
        title: "Verificación Pre-Exportación, PDFs Oficiales (Todos los Anexos) y Exención",
        whatToEnter: "Revisa arriba la Lista de Verificación Pre-Exportación: al llegar a 6/6 Listos en verde, el borde de Paquete Completo cambia a verde. Pulsa '💾 Guardar Paquete Completo' (muestra el aviso legal obligatorio y guarda en tu PC y Bóveda cifrada sin abrir navegador externo) o '👁️ Ver Paquete Completo' para verlo en el visor flotante/pantalla completa integrado. Debajo tienes Enlaces Oficiales del IRS y la Exención Bilingüe.",
        autoDoes: "Une y aplana Form 1040 + todos los anexos aplicables (1, 1-A, 2, 3, 3-A, A, B, C, D, 8949, SE, 8812, EIC, 8962) en el orden oficial del IRS sin errores en Edge/navegadores, estampa dos apellidos, SSN, VIN y casillas X, conserva copia cifrada en Bóveda y crea la Exención Bilingüe EN+ES.",
      },
    },
    {
      step: 10,
      tab: "tools",
      icon: "🧰",
      en: {
        title: "Built-In Floating Tools, TextoDocx & TaxPrep AI Assistant (100% Offline)",
        whatToEnter: "Click '🧰 Tools' in the top bar to open one or several independent movable windows while working on your return: Calculator (with operation history), Per-Profile Notes, Amount & Mileage Adder (2026 IRS mileage rates), Days & Deadlines Calculator, SSN/EIN/ITIN/Routing Validator (with password masking for SSN/ITIN), Missing Docs Checklist, TextoDocx (US Letter 8.5\" × 11\" studio), and ✨ TaxPrep AI Assistant (also accessible from FAQs).",
        autoDoes: "All 8 tools run 100% offline, switch language automatically with Settings, store Notes/TextoDocx/Adder/Checklist AES-256-GCM encrypted per profile in SQLite (included in .zip backups), and support right-click Copy/Cut/Paste. TaxPrep AI answers Form 1040 & IRS tax-law questions and explains your open return's calculations live in RAM without ever showing or saving SSNs.",
      },
      es: {
        title: "Herramientas Flotantes, TextoDocx y Asistente IA TaxPrep (100% Offline)",
        whatToEnter: "Pulsa '🧰 Herramientas' en la barra superior para abrir una o varias ventanas flotantes simultáneas: Calculadora (con historial), Bloc de Notas por perfil, Sumadora de Montos/Millas (tarifa IRS 2026), Fechas y Plazos, Validador SSN/EIN/ITIN/Routing (con protección oculta para SSN/ITIN), Documentos Pendientes, TextoDocx (hoja Carta 8.5\" × 11\") y ✨ Asistente IA TaxPrep (también accesible desde Preguntas Frecuentes).",
        autoDoes: "Las 8 herramientas funcionan 100% sin internet, cambian de idioma junto con Ajustes, guardan Notas/TextoDocx/Sumadora/Pendientes cifrados con AES-256-GCM por perfil en SQLite y admiten clic derecho Copiar/Cortar/Pegar. TaxPrep IA responde dudas oficiales del IRS/Form 1040 y explica en vivo los cálculos de tu perfil en RAM sin mostrar ni guardar SSN.",
      },
    },
    {
      step: 11,
      tab: "settings",
      icon: "⚙️",
      en: {
        title: "Settings (⚙️): AES-256 Encryption, Password Lock (🔒), Backup (.zip) & Updates",
        whatToEnter: "Click the ⚙️ Gear icon at the top-right to switch Light/Dark Mode or Language (EN/ES — updates TaxPrep and all 8 tools instantly), verify your Local AES-256-GCM Encryption status, configure local Username & Password lock, export/restore a Portable Backup (.zip), check version/release notes with the Microsoft Store button, or read the bilingual Terms & Conditions.",
        autoDoes: "Protects profiles, tools data & Vault files at rest with AES-256-GCM + Windows DPAPI (auto-migrating older profiles), stores optional login passwords with PBKDF2-SHA256, re-encrypts restored .zip backups automatically, and permanently wipes deleted profiles + compacts SQLite (VACUUM) leaving zero trace.",
      },
      es: {
        title: "Ajustes (⚙️): Cifrado AES-256, Contraseña (🔒), Respaldo (.zip) y Actualizaciones",
        whatToEnter: "Pulsa ⚙️ arriba a la derecha para cambiar Modo Claro/Oscuro o Idioma (ES/EN — sincroniza TaxPrep y las 8 herramientas al instante), verificar el estado del Cifrado Local AES-256-GCM, activar Usuario y Contraseña, Exportar/Restaurar Respaldo (.zip), revisar versión/novedades en Microsoft Store o consultar los Términos y Condiciones bilingües.",
        autoDoes: "Protege perfiles, herramientas y archivos de la Bóveda en disco con AES-256-GCM + Windows DPAPI (migrando perfiles anteriores automáticamente), guarda contraseñas con PBKDF2-SHA256, vuelve a cifrar los respaldos .zip al restaurarlos y borra sin rastro (VACUUM) al eliminar un perfil.",
      },
    },
  ],

  faqs: [
    // SINGLE
    {
      status: "single",
      en: {
        tag: "Single",
        q: "When should I choose 'Single' on Form 1040, and what is the 2026 standard deduction?",
        a: "Choose Single if on December 31, 2026 you were unmarried or legally separated under a divorce or separate maintenance decree, and you do not qualify for Head of Household (HOH) or Qualifying Surviving Spouse (QSS). The 2026 Single standard deduction is $16,100 (plus $2,050 if born before Jan 2, 1962 or blind).",
      },
      es: {
        tag: "Single (Soltero)",
        q: "¿Cuándo debo elegir 'Single' en la Forma 1040 y cuál es la deducción estándar 2026?",
        a: "Elige Soltero si al 31 de diciembre de 2026 no estabas casado o estabas legalmente separado por decreto de divorcio o manutención separada, y no calificas como Cabeza de Familia (HOH) ni Cónyuge Sobreviviente (QSS). La deducción estándar 2026 es de $16,100 (más $2,050 si naciste antes del 2 de enero de 1962 o tienes ceguera).",
      },
    },
    {
      status: "single",
      en: {
        tag: "Single",
        q: "Can a Single filer claim the new 2026 Schedule 1-A deductions (tips, overtime, car loan, senior bonus)?",
        a: "Yes. Single filers can claim: up to $25,000 in qualified tips (phaseout starts at $150,000 MAGI), up to $12,500 in qualified overtime ($150,000 MAGI phaseout), up to $10,000 in qualifying U.S.-assembled car loan interest ($100,000 MAGI phaseout), and the $6,000 Seniors 65+ bonus ($75,000 MAGI phaseout).",
      },
      es: {
        tag: "Single (Soltero)",
        q: "¿Puede un contribuyente Soltero reclamar las nuevas deducciones 2026 del Schedule 1-A?",
        a: "Sí. Quien declara Single puede reclamar: hasta $25,000 en propinas calificadas (reducción desde $150,000 MAGI), hasta $12,500 en horas extra calificadas (desde $150,000 MAGI), hasta $10,000 en intereses de préstamo de auto ensamblado en EE. UU. (desde $100,000 MAGI) y el bono de $6,000 para mayores de 65 años (desde $75,000 MAGI).",
      },
    },

    // MFJ
    {
      status: "mfj",
      en: {
        tag: "MFJ",
        q: "When can we file Married Filing Jointly (MFJ) and what is our 2026 standard deduction?",
        a: "You can choose MFJ if you were married as of December 31, 2026 (even if only one spouse had income), or if your spouse passed away in 2026 and you did not remarry. The 2026 MFJ standard deduction is $32,200 (+$1,650 per spouse age 65+ or blind), and non-itemizers can deduct up to $2,000 in cash charity on Line 12f.",
      },
      es: {
        tag: "MFJ (Casados en Conjunto)",
        q: "¿Cuándo podemos declarar Casado en Conjunto (MFJ) y cuál es la deducción estándar 2026?",
        a: "Puedes elegir MFJ si estaban casados al 31 de diciembre de 2026 (aunque solo uno haya tenido ingresos), o si tu cónyuge falleció en 2026 y no te volviste a casar. La deducción estándar 2026 es de $32,200 (+$1,650 por cada cónyuge mayor de 65 años o con ceguera), y en la línea 12f pueden deducir hasta $2,000 en donativos en efectivo si no detallan.",
      },
    },
    {
      status: "mfj",
      en: {
        tag: "MFJ",
        q: "Why do married couples usually get higher credits and deductions with MFJ vs. MFS?",
        a: "Under 2026 IRS rules, married couples must file MFJ to claim the new Schedule 1-A deductions for Tips (Part II), Overtime (Part III, up to $25,000), and Seniors 65+ (Part V, up to $12,000), as well as the Earned Income Credit (unless separated rules apply) and Student Loan Interest deduction. MFJ also doubles MAGI phaseout thresholds.",
      },
      es: {
        tag: "MFJ (Casados en Conjunto)",
        q: "¿Por qué suele convenir más MFJ que MFS para parejas casadas en 2026?",
        a: "Según las reglas 2026 del IRS, si estás casado debes declarar en conjunto (MFJ) para poder reclamar las nuevas deducciones del Schedule 1-A por Propinas (Parte II), Horas Extra (Parte III, hasta $25,000) y Bono Senior 65+ (Parte V, hasta $12,000), además de la deducción de intereses estudiantiles y el EIC (salvo excepciones de separación).",
      },
    },

    // MFS
    {
      status: "mfs",
      en: {
        tag: "MFS",
        q: "What are the major 2026 restrictions if I choose Married Filing Separately (MFS)?",
        a: "On MFS: (1) Your standard deduction is $16,100, OR $0 if your spouse itemizes on a separate return (Line 12b). (2) Capital loss deduction is capped at -$1,500 instead of -$3,000. (3) You cannot claim Schedule 1-A Tips, Overtime, or Seniors 65+ deductions, nor Student Loan Interest. (4) Exception: Schedule 1-A Part IV (Car Loan Interest up to $10,000) IS allowed on MFS!",
      },
      es: {
        tag: "MFS (Casados por Separado)",
        q: "¿Qué restricciones importantes tiene Casado Declarando por Separado (MFS) en 2026?",
        a: "En MFS: (1) Tu deducción estándar es $16,100, pero baja a $0 si tu cónyuge detalla deducciones (línea 12b). (2) El límite de pérdida de capital neta es -$1,500 (en vez de -$3,000). (3) No se permiten las deducciones de Propinas, Horas Extra ni Seniors 65+ del Schedule 1-A, ni intereses estudiantiles. (4) Excepción: el interés de préstamo de auto (Schedule 1-A Parte IV) SÍ está permitido en MFS.",
      },
    },
    {
      status: "mfs",
      en: {
        tag: "MFS",
        q: "Do I still enter my spouse's name and SSN when filing MFS?",
        a: "Yes. Form 1040 requires you to check Married Filing Separately, enter your spouse's full name on the MFS line, and enter your spouse's SSN/ITIN in the top spouse SSN box (or write 'NRA' if applicable per IRS instructions).",
      },
      es: {
        tag: "MFS (Casados por Separado)",
        q: "¿Debo poner el nombre y SSN de mi cónyuge si declaro por separado (MFS)?",
        a: "Sí. En la Forma 1040 debes marcar MFS, escribir el nombre completo de tu cónyuge en la línea de MFS e ingresar su SSN/ITIN en la casilla superior de SSN del cónyuge.",
      },
    },

    // HOH
    {
      status: "hoh",
      en: {
        tag: "HOH",
        q: "How do I qualify for Head of Household (HOH) — 'Jefe de Familia' — in 2026?",
        a: "You generally must meet all three IRS tests: (1) You were unmarried or considered unmarried on Dec 31, 2026 (if married, you lived apart from your spouse for the last 6 months of 2026 and maintained the home for your child). (2) You paid more than half (>50%) of the cost of keeping up a home for 2026. (3) A qualifying person lived with you for more than half the year (except dependent parents, who may live separately). Standard deduction: $24,150 (+$2,050 if 65+ or blind).",
      },
      es: {
        tag: "HOH (Cabeza de Familia)",
        q: "¿Cómo califico como Cabeza de Familia / Jefe de Familia (HOH) en 2026?",
        a: "Debes cumplir los 3 requisitos del IRS: (1) No estar casado al 31 de dic de 2026 (o considerarse no casado si viviste separado los últimos 6 meses del año manteniendo el hogar de tu hijo). (2) Haber pagado más de la mitad (>50%) de los gastos del hogar en 2026. (3) Una persona calificante (generalmente hijo/dependiente) vivió contigo más de la mitad del año (salvo padres dependientes). Deducción estándar 2026: $24,150 (+$2,050 si 65+ o ciego).",
      },
    },
    {
      status: "hoh",
      en: {
        tag: "HOH",
        q: "What if my qualifying child for HOH is not claimed as my dependent (e.g., released to the other parent)?",
        a: "You may still qualify for HOH if the qualifying child lived with you more than half the year and you allowed the other parent to claim them as a dependent. In Form 1040, enter that child's name on the 'If you checked HOH or QSS, enter child's name if not your dependent' line.",
      },
      es: {
        tag: "HOH (Cabeza de Familia)",
        q: "¿Qué pasa si el hijo que me califica para HOH es reclamado por el otro padre?",
        a: "Aún puedes calificar para HOH si el hijo vivió contigo más de la mitad del año y cediste la exención de dependiente al otro padre. En ese caso, la Forma 1040 pide anotar el nombre de ese hijo no dependiente en la línea debajo de HOH.",
      },
    },

    // QSS
    {
      status: "qss",
      en: {
        tag: "QSS",
        q: "Who qualifies as Qualifying Surviving Spouse (QSS) in 2026?",
        a: "You may file QSS in 2026 if ALL apply: (1) Your spouse died in 2024 or 2025 and you did not remarry before the end of 2026; (2) You could have filed MFJ in the year of death; (3) You have a child or stepchild you can claim as a dependent (not a foster child) who lived in your home all of 2026; and (4) You paid more than half the cost of keeping up that home. QSS gives the same $32,200 standard deduction and tax brackets as MFJ.",
      },
      es: {
        tag: "QSS (Cónyuge Sobreviviente)",
        q: "¿Quién califica como Cónyuge Sobreviviente Calificado (QSS) en 2026?",
        a: "Puedes declarar QSS en 2026 si cumples TODO lo siguiente: (1) Tu cónyuge falleció en 2024 o 2025 y no te volviste a casar antes de terminar 2026; (2) Podías declarar MFJ en el año del fallecimiento; (3) Un hijo o hijastro dependiente vivió en tu hogar todo el año 2026; y (4) Pagaste más de la mitad de los gastos del hogar. Otorga la misma deducción estándar ($32,200) y tablas que MFJ.",
      },
    },

    // GENERAL 1040
    {
      status: "all",
      en: {
        tag: "General 1040",
        q: "What is the new 2026 Form 1040 Line 12f charitable deduction?",
        a: "Starting in 2026, taxpayers who take the Standard Deduction (instead of itemizing on Schedule A) can deduct cash contributions to qualifying charities on Form 1040 Line 12f: up to $1,000 ($2,000 if Married Filing Jointly).",
      },
      es: {
        tag: "General 1040",
        q: "¿Qué es la nueva línea 12f de caridad en la Forma 1040 del 2026?",
        a: "A partir de 2026, quienes toman la Deducción Estándar (sin detallar en Schedule A) pueden deducir donativos hechos en efectivo a organizaciones calificadas en la línea 12f: hasta $1,000 ($2,000 si declaran Casados en Conjunto MFJ).",
      },
    },
    {
      status: "all",
      en: {
        tag: "General 1040",
        q: "How do Child Tax Credit (CTC $2,200) and Other Dependent Credit ($500) work in 2026?",
        a: "A qualifying child under age 17 at the end of 2026 with a valid work-authorized SSN can provide up to $2,200 in Child Tax Credit (Line 19) and up to $1,700 refundable Additional Child Tax Credit (Line 28). Other qualifying dependents can provide up to $500 (Credit for Other Dependents). Phaseout begins over $200,000 MAGI ($400,000 MFJ).",
      },
      es: {
        tag: "General 1040",
        q: "¿Cómo funcionan el Crédito por Hijos (CTC $2,200) y Otros Dependientes ($500) en 2026?",
        a: "Un hijo calificado menor de 17 años al cierre de 2026 con SSN válido otorga hasta $2,200 de crédito (línea 19) y hasta $1,700 reembolsable como ACTC (línea 28). Otros dependientes calificantes otorgan hasta $500 (ODC). La reducción gradual inicia arriba de $200,000 MAGI ($400,000 MFJ).",
      },
    },
    {
      status: "all",
      en: {
        tag: "General 1040",
        q: "What is Line 32b (Schedule 3-A) on the 2026 Form 1040?",
        a: "The 2026 draft Form 1040 includes Schedule 3-A (Line 32b) for PRWORA federal public benefit eligibility adjustments on refundable credits (lines 27a, 28, 29) if the taxpayer/spouse is not an eligible citizen/national/qualified alien or elects to opt out.",
      },
      es: {
        tag: "General 1040",
        q: "¿Qué significa la línea 32b (Schedule 3-A) en la Forma 1040 del 2026?",
        a: "La Forma 1040 del 2026 añade la línea 32b (Schedule 3-A) para ajustes de elegibilidad PRWORA sobre ciertos créditos reembolsables (líneas 27a EIC, 28 ACTC y 29 AOTC) si el contribuyente/cónyuge no es ciudadano, nacional o residente calificado elegible, o si elige excluirse.",
      },
    },

    // IRS SEASON DATES & OFFICIAL LINKS
    {
      status: "dates",
      en: {
        tag: "IRS Season Dates",
        q: "When does the IRS tax filing season start and end?",
        a: "Employers and banks must generally send W-2 and most 1099 forms by January 31. The IRS typically opens acceptance of individual tax returns in late January (the exact start date is announced each winter in the IRS Newsroom). The standard deadline to file your 2026 federal Form 1040 and pay any tax owed is April 15, 2027.",
        links: [
          { label: "IRS Newsroom (Opening Date) ↗", url: "https://www.irs.gov/newsroom" },
          { label: "When to File (IRS.gov) ↗", url: "https://www.irs.gov/filing/individuals/when-to-file" },
        ],
      },
      es: {
        tag: "Temporada IRS",
        q: "¿Cuándo inicia y termina la temporada de impuestos en el IRS?",
        a: "Los empleadores y bancos suelen tener hasta el 31 de enero para enviar las formas W-2 y la mayoría de las 1099. El IRS normalmente abre el recibo oficial de declaraciones a finales de enero (anunciando la fecha exacta cada diciembre/enero en su sala de prensa). La fecha límite ordinaria para declarar y pagar el año fiscal 2026 es el 15 de abril de 2027.",
        links: [
          { label: "Noticias del IRS (Fecha de Inicio) ↗", url: "https://www.irs.gov/es/newsroom" },
          { label: "Cuándo Declarar (IRS.gov) ↗", url: "https://www.irs.gov/es/filing/individuals/when-to-file" },
        ],
      },
    },
    {
      status: "dates",
      en: {
        tag: "Deadlines & Extensions",
        q: "How do the April 15 ordinary deadline and Form 4868 extension (October 15) work?",
        a: "Filing Form 4868 before April 15, 2027 gives an automatic 6-month extension to FILE until October 15, 2027 — however, it is NOT an extension to PAY. Estimated tax owed must still be paid by April 15 to avoid interest and penalties. Special automatic extensions also apply to federally declared disaster areas, military combat zones, and U.S. citizens living abroad.",
        links: [
          { label: "Extensions / Form 4868 (IRS.gov) ↗", url: "https://www.irs.gov/forms-pubs/extension-of-time-to-file-your-tax-return" },
          { label: "IRS Payment Plans ↗", url: "https://www.irs.gov/payments" },
        ],
      },
      es: {
        tag: "Fechas Límite y Prórroga",
        q: "¿Cómo funcionan la fecha límite del 15 de abril y la prórroga Form 4868 (15 de octubre)?",
        a: "Enviar el Form 4868 antes del 15 de abril de 2027 otorga 6 meses automáticos extra para DECLARAR hasta el 15 de octubre de 2027, pero NO extiende el plazo para PAGAR: cualquier impuesto adeudado sigue venciendo el 15 de abril para evitar multas e intereses. Existen prórrogas especiales por desastres federales, servicio militar en zona de combate o residir fuera de EE. UU. y Puerto Rico.",
        links: [
          { label: "Prórrogas y Form 4868 (IRS.gov) ↗", url: "https://www.irs.gov/es/forms-pubs/extension-of-time-to-file-your-tax-return" },
          { label: "Planes de Pago del IRS ↗", url: "https://www.irs.gov/es/payments" },
        ],
      },
    },
    {
      status: "dates",
      en: {
        tag: "Official IRS Info & Refunds",
        q: "Where can I check my refund status and official IRS information?",
        a: "Use only official .gov websites to check updates, tax tables, or track your refund 24 hours after e-filing (or 4 weeks after mailing a paper return). You can also review Form 1040 instructions directly on IRS.gov.",
        links: [
          { label: "Where's My Refund? (IRS.gov) ↗", url: "https://www.irs.gov/refunds" },
          { label: "Official IRS.gov Portal ↗", url: "https://www.irs.gov/" },
          { label: "About Form 1040 ↗", url: "https://www.irs.gov/forms-pubs/about-form-1040" },
        ],
      },
      es: {
        tag: "Información y Reembolso",
        q: "¿Dónde puedo ver el estado de mi reembolso y conseguir información oficial del IRS en español?",
        a: "Consulta siempre páginas oficiales terminadas en .gov para revisar avisos de temporada, instrucciones del Form 1040 o rastrear tu reembolso (disponible 24 horas después de declarar electrónicamente o 4 semanas tras enviar por correo postal).",
        links: [
          { label: "¿Dónde está mi reembolso? (IRS.gov) ↗", url: "https://www.irs.gov/es/wheres-my-refund" },
          { label: "Portal Oficial IRS.gov en Español ↗", url: "https://www.irs.gov/es" },
          { label: "Acerca del Form 1040 ↗", url: "https://www.irs.gov/es/forms-pubs/about-form-1040" },
        ],
      },
    },
  ],
};
