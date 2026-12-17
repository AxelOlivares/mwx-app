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
        background:
            radial-gradient(1200px 620px at 18% -12%, rgba(45, 212, 191, 0.055), transparent 62%),
            var(--mw-bg);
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
    [data-testid="stHeaderActionElements"],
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

    .mw-mobile-brand {
        display: none;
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
        font-size: 30px;
        line-height: 37px;
        font-weight: 600;
        letter-spacing: -0.02em;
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
        transition: border-color 150ms ease, background-color 150ms ease;
    }

    .mw-stat:hover {
        border-color: #355067;
        background: #121B25;
    }

    .mw-stat__top {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-bottom: 2px;
    }

    .mw-stat__icon {
        display: grid;
        place-items: center;
        width: 26px;
        height: 26px;
        flex: 0 0 26px;
        border-radius: 8px;
        background: var(--mw-surface-high);
        border: 1px solid var(--mw-border);
        font-size: 13px;
    }

    .mw-stat__detail {
        color: #7D8B9B;
        font-size: 11px;
        line-height: 16px;
    }

    .mw-stat--accent {
        border-color: rgba(45, 212, 191, 0.38);
    }

    .mw-stat--accent .mw-stat__icon {
        background: rgba(45, 212, 191, 0.12);
        border-color: rgba(45, 212, 191, 0.35);
    }

    .mw-stat--success {
        border-color: rgba(52, 211, 153, 0.32);
    }

    .mw-stat--success .mw-stat__icon {
        background: rgba(52, 211, 153, 0.12);
        border-color: rgba(52, 211, 153, 0.3);
    }

    .mw-stat--violet {
        border-color: rgba(139, 124, 246, 0.32);
    }

    .mw-stat--violet .mw-stat__icon {
        background: rgba(139, 124, 246, 0.12);
        border-color: rgba(139, 124, 246, 0.3);
    }

    .mw-stat--warning {
        border-color: rgba(251, 191, 36, 0.32);
    }

    .mw-stat--warning .mw-stat__icon {
        background: rgba(251, 191, 36, 0.12);
        border-color: rgba(251, 191, 36, 0.3);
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
        background: rgba(52, 211, 153, 0.08);
    }

    .mw-chip--warning {
        border-color: rgba(251, 191, 36, 0.5);
        color: #FDE68A;
        background: rgba(251, 191, 36, 0.08);
    }

    .mw-chip--danger {
        border-color: rgba(248, 113, 113, 0.5);
        color: #FECACA;
        background: rgba(248, 113, 113, 0.08);
    }

    .mw-chip--accent {
        border-color: rgba(45, 212, 191, 0.5);
        color: var(--mw-accent);
        background: rgba(45, 212, 191, 0.08);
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

    /* ------------------------------- Inicio ------------------------------- */
    .mw-hero {
        position: relative;
        display: flex;
        align-items: stretch;
        justify-content: space-between;
        gap: 24px;
        overflow: hidden;
        padding: 28px 32px;
        margin: 2px 0 16px;
        border: 1px solid var(--mw-border);
        border-radius: 16px;
        background:
            linear-gradient(135deg, #0F1A22 0%, #111821 58%, #101A23 100%);
    }

    .mw-hero::after {
        content: "";
        position: absolute;
        right: -80px;
        bottom: -140px;
        width: 340px;
        height: 340px;
        border-radius: 50%;
        background: radial-gradient(circle, rgba(45, 212, 191, 0.14), transparent 66%);
        pointer-events: none;
    }

    .mw-hero__copy {
        position: relative;
        z-index: 1;
        max-width: 680px;
    }

    .mw-hero__eyebrow {
        margin: 0 0 8px;
        color: var(--mw-accent);
        font-size: 11px;
        line-height: 16px;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
    }

    .mw-hero h1 {
        margin: 0 0 8px;
        color: var(--mw-text);
        font-size: 36px;
        line-height: 42px;
        font-weight: 650;
        letter-spacing: -0.025em;
    }

    .mw-hero__lead {
        margin: 0;
        color: var(--mw-muted);
        font-size: 15px;
        line-height: 23px;
        max-width: 64ch;
    }

    .mw-hero__chips {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin-top: 18px;
    }

    .mw-hero__chips strong {
        color: var(--mw-text);
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }

    .mw-hero__panel {
        position: relative;
        z-index: 1;
        display: flex;
        flex-direction: column;
        gap: 10px;
        min-width: 240px;
        padding: 20px;
        border: 1px solid var(--mw-border);
        border-radius: 12px;
        background: rgba(11, 15, 20, 0.55);
    }

    .mw-live {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        color: var(--mw-success);
        font-size: 10px;
        line-height: 14px;
        font-weight: 700;
        letter-spacing: 0.09em;
        text-transform: uppercase;
    }

    .mw-live i {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: var(--mw-success);
        box-shadow: 0 0 0 4px rgba(52, 211, 153, 0.12);
    }

    .mw-hero__metric-value {
        color: var(--mw-text);
        font-size: 48px;
        line-height: 1;
        font-weight: 700;
        letter-spacing: -0.03em;
        font-variant-numeric: tabular-nums;
    }

    .mw-hero__metric-label {
        display: block;
        margin-top: 6px;
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 17px;
    }

    .mw-hero__foot {
        margin-top: auto;
        padding-top: 10px;
        border-top: 1px solid var(--mw-border);
        color: #6F8093;
        font-size: 10px;
        line-height: 15px;
    }

    .mw-section-title {
        margin: 4px 0 10px;
    }

    .mw-section-title h2 {
        margin: 0;
        color: var(--mw-text);
        font-size: 16px;
        line-height: 22px;
        font-weight: 650;
        letter-spacing: -0.01em;
    }

    .mw-section-title p {
        margin: 2px 0 0;
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 18px;
    }

    .mw-campaign {
        padding: 16px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        background: var(--mw-surface);
    }

    .mw-campaign__head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        margin-bottom: 14px;
    }

    .mw-campaign__type {
        color: var(--mw-muted);
        font-size: 12px;
        font-weight: 600;
    }

    .mw-campaign__numbers {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 12px;
    }

    .mw-campaign__numbers div {
        display: flex;
        flex-direction: column;
        gap: 1px;
    }

    .mw-campaign__numbers strong {
        color: var(--mw-text);
        font-size: 24px;
        line-height: 28px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }

    .mw-campaign__numbers span {
        color: var(--mw-muted);
        font-size: 11px;
        line-height: 16px;
    }

    .mw-progress {
        height: 8px;
        overflow: hidden;
        border-radius: 999px;
        background: #1E2937;
    }

    .mw-progress span {
        display: block;
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, #2DD4BF, #5EEAD4);
    }

    .mw-campaign__foot {
        display: flex;
        justify-content: space-between;
        gap: 10px;
        margin-top: 8px;
        color: #7D8B9B;
        font-size: 11px;
        line-height: 16px;
    }

    .mw-feed {
        overflow: hidden;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        background: var(--mw-surface);
    }

    .mw-feed__item {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 11px 14px;
        border-bottom: 1px solid var(--mw-border);
    }

    .mw-feed__item:last-child {
        border-bottom: 0;
    }

    .mw-feed__icon {
        display: grid;
        place-items: center;
        width: 30px;
        height: 30px;
        flex: 0 0 30px;
        border: 1px solid var(--mw-border);
        border-radius: 8px;
        background: var(--mw-surface-high);
        font-size: 13px;
    }

    .mw-feed__body {
        display: flex;
        flex-direction: column;
        min-width: 0;
        flex: 1;
    }

    .mw-feed__body strong {
        color: var(--mw-text);
        font-size: 13px;
        line-height: 18px;
        font-weight: 600;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .mw-feed__body span {
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 17px;
    }

    .mw-feed__meta {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 2px;
        flex: 0 0 auto;
        color: #6F8093;
        font-size: 11px;
        line-height: 16px;
    }

    .mw-feed__meta a {
        color: var(--mw-accent);
        font-size: 11px;
        text-decoration: none;
    }

    .mw-feed__meta a:hover {
        text-decoration: underline;
    }

    .mw-fleet {
        padding: 16px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        background: var(--mw-surface);
    }

    .mw-fleet__head {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 10px;
    }

    .mw-fleet__head strong {
        color: var(--mw-text);
        font-size: 30px;
        line-height: 34px;
        font-weight: 700;
        letter-spacing: -0.02em;
        font-variant-numeric: tabular-nums;
    }

    .mw-fleet__head span {
        margin-left: 6px;
        color: var(--mw-muted);
        font-size: 12px;
    }

    .mw-fleet__muted {
        margin-left: 0 !important;
        color: #7D8B9B !important;
        font-size: 11px !important;
    }

    .mw-meter {
        display: flex;
        gap: 2px;
        height: 10px;
        margin: 14px 0 12px;
        overflow: hidden;
        border-radius: 999px;
        background: #1E2937;
    }

    .mw-meter span {
        display: block;
        height: 100%;
        min-width: 2px;
    }

    .mw-legend {
        display: flex;
        flex-wrap: wrap;
        gap: 8px 14px;
    }

    .mw-legend__item {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 17px;
    }

    .mw-legend__item i {
        width: 8px;
        height: 8px;
        flex: 0 0 8px;
        border-radius: 50%;
    }

    .mw-legend__item strong {
        color: var(--mw-text);
        font-weight: 600;
        font-variant-numeric: tabular-nums;
    }

    .mw-fleet__tiers {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        gap: 6px 12px;
        margin-top: 14px;
        padding-top: 12px;
        border-top: 1px solid var(--mw-border);
        color: var(--mw-muted);
        font-size: 11px;
        line-height: 16px;
    }

    .mw-fleet__tiers strong {
        color: var(--mw-text);
        font-weight: 600;
        font-variant-numeric: tabular-nums;
    }

    .st-key-home_step_1,
    .st-key-home_step_2,
    .st-key-home_step_3 {
        height: 100%;
        padding: 16px;
        border: 1px solid var(--mw-border);
        border-radius: var(--mw-radius-card);
        background: var(--mw-surface);
    }

    .st-key-home_step_1 > [data-testid="stElementContainer"],
    .st-key-home_step_2 > [data-testid="stElementContainer"],
    .st-key-home_step_3 > [data-testid="stElementContainer"],
    .st-key-home_step_1 [data-testid="stButton"],
    .st-key-home_step_2 [data-testid="stButton"],
    .st-key-home_step_3 [data-testid="stButton"] {
        width: 100% !important;
        max-width: 100% !important;
    }

    .st-key-home_step_1 .stMarkdown,
    .st-key-home_step_2 .stMarkdown,
    .st-key-home_step_3 .stMarkdown,
    .st-key-home_step_1 [data-testid="stMarkdownContainer"],
    .st-key-home_step_2 [data-testid="stMarkdownContainer"],
    .st-key-home_step_3 [data-testid="stMarkdownContainer"] {
        width: 100% !important;
        max-width: 100% !important;
    }

    .st-key-home_step_1 button,
    .st-key-home_step_2 button,
    .st-key-home_step_3 button {
        width: 100% !important;
    }

    .mw-step__num {
        display: inline-grid;
        place-items: center;
        width: 28px;
        height: 28px;
        margin-bottom: 10px;
        border: 1px solid rgba(45, 212, 191, 0.4);
        border-radius: 9px;
        background: rgba(45, 212, 191, 0.1);
        color: var(--mw-accent);
        font-size: 12px;
        font-weight: 700;
    }

    .mw-step h3 {
        margin: 0 0 4px;
        color: var(--mw-text);
        font-size: 14px;
        line-height: 20px;
        font-weight: 650;
    }

    .mw-step p {
        margin: 0 0 10px;
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 18px;
    }

    /* ------------------------------ Login --------------------------------- */
    .mw-login-hero {
        max-width: 540px;
        padding: 6px 10px 6px 4px;
    }

    .mw-login-hero__eyebrow {
        margin: 0;
        color: var(--mw-accent);
        font-size: 11px;
        line-height: 16px;
        font-weight: 700;
        letter-spacing: 0.09em;
        text-transform: uppercase;
    }

    .mw-login-hero h1 {
        margin: 10px 0 12px;
        color: var(--mw-text);
        font-size: 40px;
        line-height: 46px;
        font-weight: 650;
        letter-spacing: -0.03em;
    }

    .mw-login-hero__lead {
        margin: 0;
        max-width: 50ch;
        color: var(--mw-muted);
        font-size: 15px;
        line-height: 24px;
    }

    .mw-login-features {
        display: grid;
        gap: 12px;
        margin-top: 22px;
    }

    .mw-login-feature {
        display: flex;
        align-items: flex-start;
        gap: 12px;
    }

    .mw-login-feature > span {
        display: grid;
        place-items: center;
        width: 34px;
        height: 34px;
        flex: 0 0 34px;
        border: 1px solid var(--mw-border);
        border-radius: 9px;
        background: var(--mw-surface-high);
        font-size: 15px;
    }

    .mw-login-feature strong {
        display: block;
        color: var(--mw-text);
        font-size: 13px;
        line-height: 18px;
        font-weight: 650;
    }

    .mw-login-feature p {
        margin: 1px 0 0;
        color: var(--mw-muted);
        font-size: 12px;
        line-height: 18px;
    }

    .mw-login-hero__foot {
        margin: 24px 0 0;
        color: #61707F;
        font-size: 10px;
        line-height: 15px;
        font-weight: 600;
        letter-spacing: 0.09em;
        text-transform: uppercase;
    }

    .st-key-login_card .mw-auth-brand {
        justify-content: flex-start;
        margin: 0 0 14px;
    }

    .st-key-login_card .mw-auth-title {
        font-size: 22px;
        line-height: 28px;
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
        line-height: 22px;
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
        justify-content: flex-start !important;
        border-color: transparent !important;
        background: transparent !important;
        color: var(--mw-muted) !important;
        font-weight: 500 !important;
    }

    .st-key-btn_logout_web button p {
        width: 100%;
        text-align: left;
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

    @media (max-width: 1100px) {
        .mw-hero {
            flex-wrap: wrap;
        }

        .mw-hero__copy {
            flex: 1 1 100%;
        }

        .mw-hero__panel {
            flex: 1 1 100%;
            min-width: 0;
            flex-direction: row;
            align-items: center;
            gap: 16px;
        }

        .mw-hero__metric {
            display: flex;
            align-items: baseline;
            gap: 10px;
        }

        .mw-hero__metric-value {
            font-size: 34px;
        }

        .mw-hero__metric-label {
            margin-top: 0;
        }

        .mw-hero__metric-label br {
            display: none;
        }

        .mw-hero__foot {
            margin-top: 0;
            margin-left: auto;
            padding-top: 0;
            border-top: 0;
            text-align: right;
        }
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

        .mw-login-hero h1 {
            font-size: 30px;
            line-height: 36px;
        }

        .mw-hero {
            flex-direction: column;
            padding: 20px;
        }

        .mw-hero h1 {
            font-size: 26px;
            line-height: 32px;
        }

        .mw-hero__panel {
            min-width: 0;
            flex-direction: column;
            align-items: flex-start;
        }

        .mw-hero__metric-value {
            font-size: 38px;
        }

        .mw-hero__eyebrow {
            letter-spacing: 0.04em;
        }

        .mw-live,
        .mw-hero__foot {
            display: none;
        }

        .mw-login-hero {
            padding-right: 0;
        }

        .mw-mobile-brand {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 2px 0 12px;
        }

        [data-testid="stButtonGroup"] button {
            min-height: 38px;
            padding: 0 10px;
            font-size: 12px;
        }

        .st-key-web_nav_categoria [data-testid="stButtonGroup"] {
            gap: 0;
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


def stat(valor, etiqueta, detalle=""):
    detalle_html = f'<div class="mw-stat__detail">{_escape(detalle)}</div>' if detalle else ""
    st.markdown(
        f"""
        <div class="mw-stat">
            <div class="valor">{_escape(valor)}</div>
            <div class="etiqueta">{_escape(etiqueta)}</div>
            {detalle_html}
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
