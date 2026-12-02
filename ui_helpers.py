from typing import Iterable, Tuple
import streamlit as st

from core.database import ensure_db_ready


def inject_custom_css() -> None:
    """Apply clean medical/teal styling and typography across all pages."""
    st.markdown(
        """
        <style>
        .medlab-header {
            background: linear-gradient(135deg, #0F766E 0%, #115E59 100%);
            padding: 0.9rem 1.5rem;
            border-radius: 10px;
            color: #FFFFFF;
            margin-bottom: 1.2rem;
            box-shadow: 0 2px 6px rgba(15, 118, 110, 0.15);
        }
        .medlab-header h2,
        [data-testid="stMainBlockContainer"] .medlab-header h2 {
            margin: 0;
            padding: 0;
            font-size: 2.4rem;
            font-weight: 700;
            line-height: 1.25;
            color: #FFFFFF;
        }
        .medlab-header.medlab-login-header {
            padding: 1.5rem 2rem;
            margin-bottom: 1.4rem;
        }
        .medlab-header.medlab-login-header h1 {
            margin: 0;
            padding: 0;
            font-size: 3rem;
            font-weight: 700;
            line-height: 1.15;
            color: #FFFFFF;
        }
        .medlab-header.medlab-login-header .medlab-login-subtitle {
            margin: 0.45rem 0 0 0;
            padding: 0;
            font-size: 1.2rem;
            font-weight: 400;
            line-height: 1.35;
            color: #CCFBF1;
        }
        [data-testid="stMainBlockContainer"] h2,
        section[data-testid="stMain"] [data-testid="stHeading"] h2 {
            font-size: 1.8rem;
            font-weight: 700;
            line-height: 1.3;
            margin-top: 0.85rem;
            margin-bottom: 0.65rem;
        }
        [data-testid="stMainBlockContainer"] h3,
        section[data-testid="stMain"] [data-testid="stHeading"] h3 {
            font-size: 1.4rem;
            font-weight: 600;
            line-height: 1.35;
            margin-top: 0.7rem;
            margin-bottom: 0.5rem;
        }
        .user-card {
            background-color: #F0FDFA;
            border: 1px solid #99F6E4;
            border-radius: 8px;
            padding: 0.75rem 0.9rem;
            margin-bottom: 0.8rem;
        }
        .user-card .role-pill {
            display: inline-block;
            background-color: #0F766E;
            color: #FFFFFF;
            padding: 0.15rem 0.55rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
            margin-top: 0.25rem;
        }
        div[data-testid="stMetric"] {
            background-color: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 4px solid #0F766E;
            padding: 0.8rem 1rem;
            border-radius: 8px;
        }
        @media (max-width: 768px) {
            .medlab-header,
            [data-testid="stMainBlockContainer"] .medlab-header {
                padding: 0.75rem 1rem;
            }
            .medlab-header h2,
            [data-testid="stMainBlockContainer"] .medlab-header h2 {
                font-size: 1.65rem;
            }
            .medlab-header.medlab-login-header {
                padding: 1.1rem 1.25rem;
            }
            .medlab-header.medlab-login-header h1 {
                font-size: 2rem;
            }
            .medlab-header.medlab-login-header .medlab-login-subtitle {
                font-size: 1rem;
            }
            [data-testid="stMainBlockContainer"] h2,
            section[data-testid="stMain"] [data-testid="stHeading"] h2 {
                font-size: 1.4rem;
            }
            [data-testid="stMainBlockContainer"] h3,
            section[data-testid="stMain"] [data-testid="stHeading"] h3 {
                font-size: 1.18rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def inject_logged_out_sidebar_css() -> None:
    """Hide sidebar and collapse control completely when no user is signed in."""
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"],
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            display: none !important;
        }
        section[data-testid="stMain"],
        [data-testid="stMainBlockContainer"] {
            width: 100% !important;
            max-width: 100% !important;
            margin-left: 0 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str) -> None:
    """Render a consistent teal banner at the top of each page."""
    st.markdown(
        f"""
        <div class="medlab-header">
            <h2>{title}</h2>
        </div>
        """,
        unsafe_allow_html=True,
    )


def set_flash(key: str, message: str) -> None:
    st.session_state[f"_flash_{key}"] = message


def show_flash(key: str) -> None:
    full_key = f"_flash_{key}"
    msg = st.session_state.pop(full_key, None)
    if msg:
        st.success(msg)


def require_auth(allowed_roles: Iterable[str]) -> Tuple[dict, dict]:
    """Ensure DB is initialized and user is signed in with an allowed role."""
    ensure_db_ready()
    inject_custom_css()
    user = st.session_state.get("user")

    if not user or not user.get("user_id"):
        inject_logged_out_sidebar_css()
        st.error("Authentication required. Please sign in from the main login page.")
        st.stop()

    role = user.get("role")
    if role not in allowed_roles:
        st.error(
            f"Access denied (403). Your role '{role}' is not authorized to access this module."
        )
        st.stop()

    return user, user


def style_flag(val: str) -> str:
    """Return CSS styling for Low/Normal/High clinical flags."""
    if val == "High":
        return "background-color: #FEE2E2; color: #B91C1C; font-weight: 700;"
    if val == "Low":
        return "background-color: #FEF3C7; color: #B45309; font-weight: 700;"
    if val == "Normal":
        return "background-color: #DCFCE7; color: #15803D; font-weight: 700;"
    return ""


def style_payment_status(val: str) -> str:
    """Return CSS styling for Unpaid/Partial/Paid/Cancelled invoice statuses."""
    if val == "Paid":
        return "background-color: #DCFCE7; color: #15803D; font-weight: 700;"
    if val == "Partial":
        return "background-color: #FEF3C7; color: #B45309; font-weight: 700;"
    if val == "Unpaid":
        return "background-color: #FEE2E2; color: #B91C1C; font-weight: 700;"
    if val == "Cancelled":
        return "background-color: #E2E8F0; color: #475569; font-weight: 700;"
    return ""


def style_order_status(val: str) -> str:
    """Return CSS styling for Order_Master workflow statuses."""
    styles = {
        "Ordered": "background-color: #E0F2FE; color: #0369A1; font-weight: 700;",
        "Sample Collected": "background-color: #FEF3C7; color: #B45309; font-weight: 700;",
        "Results Entered": "background-color: #EDE9FE; color: #6D28D9; font-weight: 700;",
        "Approved": "background-color: #CCFBF1; color: #0F766E; font-weight: 700;",
        "Completed": "background-color: #DCFCE7; color: #15803D; font-weight: 700;",
        "Cancelled": "background-color: #E2E8F0; color: #475569; font-weight: 700;",
    }
    return styles.get(val, "")
