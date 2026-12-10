"""Sistema visual del dashboard MWX.

Un solo lugar para tokens, CSS y componentes HTML. Se inyecta una vez desde
`web/app.py`. Sin fuentes externas, sin gradientes decorativos y sin
animaciones: estética dark editorial, legible y accesible (AA).
"""

import html

import streamlit as st


# --------------------------------------------------------------------------- #
# Tokens y CSS
# --------------------------------------------------------------------------- #
CSS = """
<style>
    :root {
        --mw-bg: #0B0F14;
        --mw-surface: #111821;
        --mw-surface-high: #16202B;
        --mw-border: #243241;
        --mw-text: #E9EFF6;
        --mw-muted: #9BA9B8;
        --mw-accent: #2DD4BF;
        --mw-accent-ink: #04211D;
        --mw-focus: #5EEAD4;
        --mw-success: #34D399;
        --mw-warning: #FBBF24;
        --mw-danger: #F87171;
        --mw-violet: #8B7CF6;
        --mw-radius-card: 12px;
        --mw-radius-control: 10px;
        --mw-radius-chip: 999px;
        --mw-font: Inter, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }

    html, body, [data-testid="stAppViewContainer"] {
        background: var(--mw-bg);
        color: var(--mw-text);
        font-family: var(--mw-font);
    }

    /* Fuente de sistema sin romper iconos Material de Streamlit. */
    .stMarkdown, .stCaption, .stText, .stButton button,
    .stFormSubmitButton button, input, textarea, select,
    [data-baseweb="select"] {
        font-family: var(--mw-font);
    }

    [data-testid="stAppViewContainer"] .block-container {
        max-width: 1240px;
        padding: 1.5rem 1.5rem 3rem;
    }

    header[data-testid="stHeader"] {
        background: transparent;
    }

    [data-testid="stDecoration"],
    [data-testid="stSidebarNav"],
    #MainMenu,
    footer {
        display: none;
    }

    [data-testid="stToolbar"] {
        display: none;
    }

    /* ------------------------------- Sidebar ----------------------------- */
    [data-testid="stSidebar"] {
        background: var(--mw-surface);
        border-right: 1px solid var(--mw-border);
    }

    [data-testid="stSidebar"] > div:first-child {
        padding-top: 1rem;
    }

    [data-testid="stSidebar"] hr {
        border-color: var(--mw-border);
    }

    .mw-brand {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 2px 0 14px;
    }

    .mw-brand__mark {
        width: 34px;
        height: 34px;
        flex: 0 0 34px;
        display: grid;
        place-items: center;
        border-radius: 9px;
        background: var(--mw-accent);
        color: var(--mw-accent-ink);
        font-size: 14px;
        font-weight: 700;
    }

    .mw-brand__name {
        font-size: 14px;
        line-height: 18px;
        font-weight: 700;
        color: var(--mw-text);
    }

    .mw-brand__sub {
        font-size: 12px;
        line-height: 16px;
        color: var(--mw-muted);
    }

    .mw-user {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 10px 12px;
        background: var(--mw-surface-high);
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-control);
        margin-bottom: 8px;
    }

    .mw-user__name {
        font-size: 14px;
        line-height: 18px;
        font-weight: 600;
        color: var(--mw-text);
        overflow-wrap: anywhere;
    }

    .mw-user__role {
        font-size: 12px;
        line-height: 16px;
        color: var(--mw-muted);
    }

    .mw-user__dot {
        width: 8px;
        height: 8px;
        flex: 0 0 8px;
        margin-left: auto;
        border-radius: 50%;
        background: var(--mw-success);
    }

    .mw-status {
        display: grid;
        gap: 8px;
        padding: 12px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-control);
        background: var(--mw-surface-high);
    }

    .mw-status__title {
        font-size: 12px;
        line-height: 18px;
        font-weight: 600;
        color: var(--mw-muted);
    }

    .mw-status__row {
        display: flex;
        align-items: baseline;
        gap: 8px;
        font-size: 12px;
        line-height: 18px;
        color: var(--mw-muted);
    }

    .mw-status__row strong {
        font-size: 14px;
        line-height: 18px;
        font-weight: 700;
        color: var(--mw-text);
        font-variant-numeric: tabular-nums;
    }

    .mw-guide {
        margin: 0;
        padding-left: 18px;
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 19px;
    }

    .mw-guide li + li {
        margin-top: 4px;
    }

    /* --------------------------- Encabezado ------------------------------ */
    .mw-page-header {
        padding: 4px 0 18px;
        margin-bottom: 8px;
        border-bottom: 1px solid var(--mw-border);
    }

    .mw-page-header__eyebrow {
        color: var(--mw-accent);
        font-size: 12px;
        line-height: 18px;
        font-weight: 600;
        margin: 0 0 6px;
    }

    .mw-page-header h1 {
        color: var(--mw-text);
        font-size: 28px;
        line-height: 34px;
        font-weight: 600;
        letter-spacing: 0;
        margin: 0;
    }

    .mw-page-header p {
        color: var(--mw-muted);
        font-size: 14px;
        line-height: 21px;
        margin: 6px 0 0;
        max-width: 72ch;
    }

    /* --------------------------- Navegación ----------------------------- */
    /* ------------------------------ Tarjetas ----------------------------- */
    .mw-card {
        background: var(--mw-surface);
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        padding: 18px 20px;
        margin: 0 0 12px;
    }

    .mw-card__title {
        color: var(--mw-text);
        font-size: 15px;
        line-height: 22px;
        font-weight: 600;
        margin: 0 0 6px;
    }

    .mw-card__body {
        color: var(--mw-muted);
        font-size: 14px;
        line-height: 21px;
        margin: 0;
        max-width: 72ch;
    }

    .mw-stat {
        display: flex;
        flex-direction: column;
        justify-content: center;
        gap: 4px;
        min-height: 84px;
        padding: 16px;
        background: var(--mw-surface);
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
    }

    .mw-stat .valor {
        color: var(--mw-text);
        font-size: 26px;
        line-height: 30px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }

    .mw-stat .etiqueta {
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 18px;
        font-weight: 500;
    }

    .mw-chip {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        min-height: 26px;
        padding: 3px 10px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-chip);
        background: var(--mw-surface-high);
        color: var(--mw-text);
        font-size: 12px;
        line-height: 18px;
        font-weight: 500;
    }

    .mw-chip--success {
        border-color: rgba(52, 211, 153, 0.5);
        color: #A7F3D0;
    }

    .mw-chip--warning {
        border-color: rgba(251, 191, 36, 0.5);
        color: #FDE68A;
    }

    .mw-chip--danger {
        border-color: rgba(248, 113, 113, 0.5);
        color: #FECACA;
    }

    .mw-chip--accent {
        border-color: rgba(45, 212, 191, 0.5);
        color: var(--mw-accent);
    }

    .mw-empty {
        padding: 32px 20px;
        text-align: center;
        color: var(--mw-muted);
        font-size: 14px;
        line-height: 21px;
        background: rgba(17, 24, 33, 0.55);
        border: 1px dashed var(--mw-border);
        border-radius: var(--mw-radius-card);
    }

    .mw-divider {
        height: 1px;
        margin: 20px 0;
        border: 0;
        background: var(--mw-border);
    }

    /* ------------------------------ Login -------------------------------- */
    .mw-auth-spacer {
        height: 7vh;
    }

    .mw-auth-brand {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 12px;
        margin: 0 0 16px;
    }

    .mw-auth-brand .mw-brand__mark {
        width: 40px;
        height: 40px;
        flex-basis: 40px;
        border-radius: 10px;
        font-size: 16px;
    }

    .mw-auth-brand .mw-brand__name {
        font-size: 16px;
        line-height: 20px;
    }

    .mw-auth-title {
        color: var(--mw-text);
        font-size: 20px;
        line-height: 26px;
        font-weight: 600;
        margin: 0 0 2px;
    }

    .mw-auth-help {
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 18px;
        margin: 12px 0 0;
    }

    /* --------------------------- Controles ------------------------------- */
    .stButton > button,
    .stFormSubmitButton > button,
    [data-testid="stBaseButton-primary"],
    [data-testid="stBaseButton-primaryFormSubmit"],
    [data-testid="stBaseButton-secondary"],
    [data-testid="stBaseButton-secondaryFormSubmit"],
    [data-testid="stBaseButton-tertiary"] {
        min-height: 42px;
        padding: 0 16px;
        border-radius: var(--mw-radius-control);
        border: 1px solid var(--mw-border);
        background: var(--mw-surface-high);
        color: var(--mw-text);
        font-size: 14px;
        font-weight: 600;
        transition: background-color 150ms ease, border-color 150ms ease,
            color 150ms ease;
    }

    .stButton > button:hover,
    .stFormSubmitButton > button:hover,
    [data-testid="stBaseButton-secondary"]:hover,
    [data-testid="stBaseButton-secondaryFormSubmit"]:hover,
    [data-testid="stBaseButton-tertiary"]:hover {
        background: #1B2835;
        border-color: #355067;
        color: var(--mw-text);
    }

    [data-testid="stBaseButton-primary"],
    [data-testid="stBaseButton-primaryFormSubmit"],
    .stFormSubmitButton > button[kind="primary"],
    .stFormSubmitButton > button[kind="primaryFormSubmit"] {
        background: var(--mw-accent) !important;
        border-color: var(--mw-accent) !important;
        color: var(--mw-accent-ink) !important;
    }

    [data-testid="stBaseButton-primary"]:hover,
    [data-testid="stBaseButton-primaryFormSubmit"]:hover,
    .stFormSubmitButton > button[kind="primary"]:hover,
    .stFormSubmitButton > button[kind="primaryFormSubmit"]:hover {
        background: var(--mw-focus) !important;
        border-color: var(--mw-focus) !important;
        color: var(--mw-accent-ink) !important;
    }

    [data-testid="stBaseButton-primary"] p,
    [data-testid="stBaseButton-primaryFormSubmit"] p,
    [data-testid="stBaseButton-secondary"] p,
    [data-testid="stBaseButton-secondaryFormSubmit"] p,
    [data-testid="stBaseButton-tertiary"] p,
    .stButton button p,
    .stFormSubmitButton button p {
        color: inherit;
        font-weight: inherit;
    }

    .mw-btn-danger {
        background: var(--mw-danger) !important;
        border-color: var(--mw-danger) !important;
        color: #2A0B0B !important;
    }

    .mw-btn-danger:hover {
        background: #FCA5A5 !important;
        border-color: #FCA5A5 !important;
        color: #2A0B0B !important;
    }

    .stButton > button:focus-visible,
    .stFormSubmitButton > button:focus-visible,
    [data-testid="stBaseButton-primary"]:focus-visible,
    [data-testid="stBaseButton-primaryFormSubmit"]:focus-visible,
    [data-testid="stBaseButton-secondary"]:focus-visible,
    [data-testid="stBaseButton-secondaryFormSubmit"]:focus-visible,
    [data-testid="stBaseButton-tertiary"]:focus-visible,
    input:focus-visible,
    textarea:focus-visible,
    summary:focus-visible,
    a:focus-visible {
        outline: 2px solid var(--mw-focus);
        outline-offset: 2px;
        box-shadow: none;
    }

    /* ----------------------------- Formularios --------------------------- */
    [data-testid="stWidgetLabel"] {
        color: var(--mw-text);
        font-size: 13px;
        line-height: 18px;
        font-weight: 600;
        margin-bottom: 4px;
    }

    [data-testid="stWidgetLabel"] label {
        color: var(--mw-text);
        font-size: 13px;
        line-height: 18px;
        font-weight: 600;
    }

    .stTextInput input,
    .stNumberInput input,
    .stTextArea textarea,
    .stDateInput input,
    .stTimeInput input {
        min-height: 42px;
        border: 1px solid var(--mw-border) !important;
        border-radius: var(--mw-radius-control) !important;
        background: var(--mw-surface-high) !important;
        color: var(--mw-text) !important;
    }

    .stTextArea textarea {
        padding-top: 10px;
    }

    input::placeholder,
    textarea::placeholder {
        color: #6F8093;
    }

    [data-baseweb="input"],
    [data-baseweb="textarea"],
    [data-baseweb="select"] > div {
        border-color: var(--mw-border) !important;
        border-radius: var(--mw-radius-control) !important;
        background: var(--mw-surface-high) !important;
    }

    [data-baseweb="input"]:focus-within,
    [data-baseweb="textarea"]:focus-within,
    [data-baseweb="select"] > div:focus-within {
        border-color: var(--mw-focus) !important;
        box-shadow: 0 0 0 1px var(--mw-focus) !important;
    }

    /* ------------------------------ Pestañas ----------------------------- */
    [data-testid="stTabs"] [data-baseweb="tab-list"] {
        gap: 4px;
        border-bottom: 1px solid var(--mw-border);
    }

    [data-testid="stTabs"] [data-baseweb="tab"] {
        min-height: 42px;
        padding: 8px 12px;
        color: var(--mw-muted);
        font-size: 14px;
        font-weight: 600;
    }

    [data-testid="stTabs"] [data-baseweb="tab"]:hover {
        color: var(--mw-text);
    }

    [data-testid="stTabs"] [aria-selected="true"] {
        color: var(--mw-accent) !important;
    }

    [data-testid="stTabs"] [data-baseweb="tab-highlight"] {
        height: 2px;
        background: var(--mw-accent);
    }

    /* -------------------- Categorías y píldoras -------------------------- */
    [data-testid="stButtonGroup"] {
        gap: 6px;
    }

    [data-testid="stButtonGroup"] button {
        min-height: 42px;
        padding: 0 14px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-chip);
        background: var(--mw-surface);
        color: var(--mw-text);
        font-size: 13px;
        font-weight: 600;
        transition: background-color 150ms ease, border-color 150ms ease,
            color 150ms ease;
    }

    [data-testid="stButtonGroup"] button:hover {
        background: var(--mw-surface-high);
        border-color: #355067;
        color: var(--mw-text);
    }

    [data-testid="stButtonGroup"] [data-testid="stBaseButton-segmented_controlActive"],
    [data-testid="stButtonGroup"] [data-testid="stBaseButton-pillsActive"] {
        background: var(--mw-accent) !important;
        border-color: var(--mw-accent) !important;
        color: var(--mw-accent-ink) !important;
    }

    [data-testid="stButtonGroup"] [data-testid="stBaseButton-segmented_controlActive"]:hover,
    [data-testid="stButtonGroup"] [data-testid="stBaseButton-pillsActive"]:hover {
        background: var(--mw-focus) !important;
        border-color: var(--mw-focus) !important;
        color: var(--mw-accent-ink) !important;
    }

    [data-testid="stButtonGroup"] button p {
        color: inherit;
        font-weight: inherit;
    }

    [data-testid="stButtonGroup"] button:focus-visible {
        outline: 2px solid var(--mw-focus);
        outline-offset: 2px;
        box-shadow: none;
    }

    /* Categorías: un solo control segmentado (no píldoras sueltas). */
    .st-key-web_nav_categoria [data-testid="stButtonGroup"] {
        gap: 2px;
        padding: 3px;
        background: var(--mw-surface);
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-control);
    }

    .st-key-web_nav_categoria [data-testid="stButtonGroup"] button {
        border-color: transparent;
        border-radius: 7px;
        background: transparent;
    }

    .st-key-web_nav_categoria [data-testid="stButtonGroup"] button:hover {
        background: var(--mw-surface-high);
        border-color: transparent;
    }

    .st-key-web_nav_categoria [data-testid="stBaseButton-segmented_controlActive"],
    .st-key-web_nav_categoria [data-testid="stBaseButton-segmented_controlActive"]:hover {
        background: #1B2835 !important;
        border-color: #355067 !important;
        color: var(--mw-text) !important;
        box-shadow: inset 0 -2px 0 var(--mw-accent);
    }

    /* Radios como chips: misma selección clara en toda la app, targets
       cómodos y sin el círculo nativo (el input sigue accesible). */
    [data-testid="stRadio"] [role="radiogroup"] {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
    }

    [data-testid="stRadio"] [role="radiogroup"] label {
        display: inline-flex;
        align-items: center;
        min-height: 40px;
        padding: 0 12px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-chip);
        background: var(--mw-surface);
        color: var(--mw-text);
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        transition: background-color 150ms ease, border-color 150ms ease;
    }

    [data-testid="stRadio"] [role="radiogroup"] label:hover {
        background: var(--mw-surface-high);
    }

    [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
        background: #1B2835;
        border-color: var(--mw-accent);
        color: var(--mw-text);
    }

    [data-testid="stRadio"] [role="radiogroup"] label > div:first-child {
        display: none;
    }

    [data-testid="stRadio"] [role="radiogroup"] label:has(input:focus-visible) {
        outline: 2px solid var(--mw-focus);
        outline-offset: 2px;
    }

    /* ----------------------------- Expanders ----------------------------- */
    [data-testid="stExpander"] {
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        background: var(--mw-surface);
        overflow: hidden;
    }

    [data-testid="stExpander"] summary {
        min-height: 42px;
        padding: 8px 14px;
        color: var(--mw-text);
        font-size: 14px;
        font-weight: 600;
    }

    [data-testid="stExpander"] summary:hover {
        background: var(--mw-surface-high);
    }

    [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
        padding: 0 14px 14px;
    }

    /* ------------------- Contenedores con borde / tablas ----------------- */
    [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: var(--mw-radius-card);
    }

    /* Tarjeta del login (scoped con `st.container(key=...)`). */
    .st-key-login_card {
        padding: 18px 20px;
        background: var(--mw-surface);
        border: 1px solid var(--mw-border) !important;
        border-radius: var(--mw-radius-card);
    }

    /* Streamlit fija el ancho inline antes del padding; se recalcula para
       que el texto no desborde la tarjeta en pantallas angostas. */
    .st-key-login_card > [data-testid="stElementContainer"] {
        width: 100% !important;
    }

    .st-key-login_card .stMarkdown {
        width: 100% !important;
    }

    .st-key-login_card [data-testid="stForm"] {
        padding: 0;
        border: 0;
        background: transparent;
    }

    [data-testid="stForm"] {
        padding: 16px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        background: var(--mw-surface);
    }

    [data-testid="stDataFrame"] {
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        overflow: hidden;
    }

    [data-testid="stDataFrame"] [role="columnheader"] {
        background: var(--mw-surface-high);
    }

    /* ------------------------------ Avisos ------------------------------- */
    [data-testid="stAlert"] {
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-control);
        background: var(--mw-surface-high);
        color: var(--mw-text);
    }

    /* El contenedor interno de Streamlit pinta el fondo azul/amarillo por
       defecto. Se deja transparente: el tipo se sigue leyendo por el icono. */
    [data-testid="stAlert"] [data-testid="stAlertContainer"] {
        background: transparent !important;
        border: 0 !important;
    }

    [data-testid="stAlert"] p {
        color: inherit;
    }

    [data-testid="stAlert"] [data-testid^="stAlertContent"] p {
        color: var(--mw-text) !important;
    }

    /* --------------------------- Tipografía ------------------------------ */
    [data-testid="stMarkdownContainer"] h1,
    [data-testid="stMarkdownContainer"] h2,
    [data-testid="stMarkdownContainer"] h3,
    [data-testid="stMarkdownContainer"] h4 {
        color: var(--mw-text);
        font-weight: 600;
        letter-spacing: 0;
    }

    [data-testid="stMarkdownContainer"] h1 {
        font-size: 24px;
        line-height: 30px;
    }

    [data-testid="stMarkdownContainer"] h2 {
        font-size: 20px;
        line-height: 27px;
    }

    [data-testid="stMarkdownContainer"] h3 {
        font-size: 15px;
        line-height: 22px;
    }

    [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] li {
        line-height: 21px;
    }

    a {
        color: var(--mw-accent);
    }

    code {
        background: var(--mw-surface-high);
        border: 1px solid var(--mw-border);
        border-radius: 6px;
        color: var(--mw-text);
    }

    /* --------------------------- Barra lateral --------------------------- */
    .st-key-btn_logout_web button {
        min-height: 36px !important;
        padding: 0 10px !important;
        border-color: transparent !important;
        background: transparent !important;
        color: var(--mw-muted) !important;
        font-weight: 500 !important;
    }

    .st-key-btn_logout_web button:hover {
        background: var(--mw-surface-high) !important;
        border-color: var(--mw-border) !important;
        color: var(--mw-text) !important;
    }

    [data-testid="stSidebar"] ::-webkit-scrollbar {
        width: 8px;
    }

    [data-testid="stSidebar"] ::-webkit-scrollbar-thumb {
        background: var(--mw-border);
        border-radius: 8px;
    }

    @media (max-width: 640px) {
        [data-testid="stAppViewContainer"] .block-container {
            padding-left: 1rem;
            padding-right: 1rem;
        }

        .mw-page-header h1 {
            font-size: 24px;
            line-height: 30px;
        }
    }

    @media (prefers-reduced-motion: reduce) {
        .stButton > button,
        .stFormSubmitButton > button,
        [data-testid="stBaseButton-primary"],
        [data-testid="stBaseButton-secondary"],
        [data-testid="stBaseButton-tertiary"],
        [data-testid="stButtonGroup"] button {
            transition: none;
        }
    }
</style>
"""


def inyectar_css():
    st.markdown(CSS, unsafe_allow_html=True)


def _sin_emoji(texto: str) -> str:
    """Quita un token decorativo inicial (emoji) sin tocar el resto."""
    limpio = str(texto or "").strip()
    partes = limpio.split(" ", 1)
    if len(partes) == 2 and partes[0] and not partes[0][0].isalnum():
        return partes[1].strip()
    return limpio


def _escape(valor) -> str:
    return html.escape(str(valor if valor is not None else ""))


def cabecera(titulo: str, subtitulo: str = "Sistema de Comunicación Estratégica"):
    """Encabezado de página: eyebrow de contexto + título + subtítulo.

    El contexto lo escribe `web/app.py` en `st.session_state["web_contexto"]`
    antes de renderizar cada operación.
    """
    contexto = _sin_emoji(st.session_state.get("web_contexto", ""))
    eyebrow = f"MWX · {contexto}" if contexto else "MWX · Centro de operaciones"
    subtitulo_html = (
        f"<p>{_escape(subtitulo)}</p>" if str(subtitulo or "").strip() else ""
    )
    st.markdown(
        f"""
        <header class="mw-page-header">
            <p class="mw-page-header__eyebrow">{_escape(eyebrow)}</p>
            <h1>{_escape(titulo)}</h1>
            {subtitulo_html}
        </header>
        """,
        unsafe_allow_html=True,
    )


def tarjeta(titulo: str, contenido: str):
    st.markdown(
        f"""
        <section class="mw-card">
            <h2 class="mw-card__title">{_escape(titulo)}</h2>
            <p class="mw-card__body">{_escape(contenido)}</p>
        </section>
        """,
        unsafe_allow_html=True,
    )


def stat(valor, etiqueta):
    st.markdown(
        f"""
        <div class="mw-stat">
            <div class="valor">{_escape(valor)}</div>
            <div class="etiqueta">{_escape(etiqueta)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def empty_state(mensaje: str):
    st.markdown(
        f'<div class="mw-empty" role="status">{_escape(mensaje)}</div>',
        unsafe_allow_html=True,
    )


def divider():
    st.markdown(
        '<div class="mw-divider" role="separator" aria-hidden="true"></div>',
        unsafe_allow_html=True,
    )


EMOJIS_PLATAFORMA = {
    "twitter": "🐦",
    "facebook": "📘",
    "instagram": "📷",
    "tiktok": "🎵",
    "X (Twitter)": "🐦",
}


def emoji_plataforma(plataforma: str) -> str:
    return EMOJIS_PLATAFORMA.get(plataforma, "📱")
