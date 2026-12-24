"""FinAssist AI — Streamlit frontend (spec Section 11).

Rules honored here:
- The UI calls the REST API only; no financial formulas, no LLM calls, no
  direct provider access (spec 4.3).
- Calculation charts use the actual tool-returned yearly_series, never
  LLM-generated numbers (spec 11).
- Demo vs live data is labeled everywhere (fixtures say "FIXTURE").
- An educational-use disclaimer is always visible.
"""

from __future__ import annotations

import os

import httpx
import pandas as pd
import streamlit as st

API_BASE = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = 60.0

st.set_page_config(page_title="FinAssist AI", page_icon="🎓", layout="wide")

# ---------------------------------------------------------------- session state
if "session_id" not in st.session_state:
    st.session_state.session_id = None
if "profile_id" not in st.session_state:
    st.session_state.profile_id = None
if "history" not in st.session_state:
    st.session_state.history = []  # list of dicts: question, response


def api_get(path: str):
    try:
        r = httpx.get(f"{API_BASE}{path}", timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as exc:
        st.error(f"API error: {exc}")
        return None


def api_send(method: str, path: str, payload: dict):
    try:
        r = httpx.request(method, f"{API_BASE}{path}", json=payload, timeout=REQUEST_TIMEOUT)
        if r.status_code >= 400:
            return {"_error": True, "status_code": r.status_code, "body": r.json()}
        return r.json()
    except httpx.HTTPError as exc:
        return {"_error": True, "status_code": 0, "body": {"message": str(exc)}}


def text(value: object) -> str:
    """Escape dollar signs, which Streamlit would otherwise render as LaTeX."""
    return str(value).replace("$", "\\$")


def usd(value: object) -> str:
    amount = float(str(value))
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


# ------------------------------------------------------------------ sidebar
st.sidebar.title("🎓 FinAssist AI")
st.sidebar.caption("Educational demonstration — not a financial advisor.")

health = api_get("/api/v1/health/ready")
if health:
    mode = health.get("mode", "demo")
    providers = health.get("providers", {})
    fixture_flags = [v.get("fixture") for v in providers.values() if isinstance(v, dict)]
    any_fixture = any(fixture_flags)
    if mode == "live" and not any_fixture:
        st.sidebar.success("🟢 Live mode — real providers")
    elif mode == "live":
        st.sidebar.warning("🟠 Live mode — some providers are fixtures (see /health/ready)")
    else:
        st.sidebar.info("🟡 Demo mode — labeled fixture data, fully offline")
    kb = health.get("knowledge_base_chunks", 0)
    st.sidebar.caption(f"Knowledge base: {kb} chunks indexed")

    with st.sidebar.expander("Profile (synthetic)", expanded=False):
        with st.form("profile_form"):
            display_name = st.text_input("Display name", value="Demo User")
            age = st.number_input("Age", min_value=18, max_value=100, value=45)
            retirement_age = st.number_input(
                "Retirement age", min_value=18, max_value=100, value=65
            )
            income = st.number_input(
                "Monthly take-home income (USD)", min_value=0.0, value=8000.0, step=100.0
            )
            expenses = st.number_input(
                "Monthly expenses (USD)", min_value=0.0, value=5600.0, step=100.0
            )
            savings = st.number_input(
                "Current savings (USD)", min_value=0.0, value=150000.0, step=1000.0
            )
            contribution = st.number_input(
                "Monthly savings contribution (USD)", min_value=0.0, value=1500.0, step=50.0
            )
            risk = st.selectbox("Risk tolerance", ["low", "medium", "high"], index=1)
            submitted = st.form_submit_button("Save profile")

        if submitted:
            payload = {
                "display_name": display_name,
                "age": int(age),
                "retirement_age": int(retirement_age),
                "monthly_take_home_income": f"{income:.2f}",
                "monthly_expenses": f"{expenses:.2f}",
                "current_savings": f"{savings:.2f}",
                "monthly_savings_contribution": f"{contribution:.2f}",
                "risk_tolerance": risk,
                "financial_goals": ["retirement", "emergency savings"],
            }
            existing = st.session_state.profile_id
            result = (
                api_send("PATCH", f"/api/v1/profiles/{existing}", payload)
                if existing
                else api_send("POST", "/api/v1/profiles", payload)
            )
            if result.get("status_code") == 404:
                # The demo API keeps profiles in memory, so a restart drops them.
                result = api_send("POST", "/api/v1/profiles", payload)
            if not result.get("_error"):
                st.session_state.profile_id = result.get("profile_id")
                st.success("Profile saved (synthetic).")
            else:
                st.error(f"Could not save profile: {result['body'].get('message')}")

        if st.session_state.profile_id:
            if st.button("Delete profile"):
                try:
                    httpx.delete(
                        f"{API_BASE}/api/v1/profiles/{st.session_state.profile_id}",
                        timeout=REQUEST_TIMEOUT,
                    )
                    st.session_state.profile_id = None
                    st.rerun()
                except httpx.HTTPError as exc:
                    st.error(f"API error: {exc}")

    if st.sidebar.button("🧹 Clear conversation"):
        st.session_state.history = []
        if st.session_state.session_id:
            try:
                httpx.delete(
                    f"{API_BASE}/api/v1/sessions/{st.session_state.session_id}",
                    timeout=REQUEST_TIMEOUT,
                )
            except httpx.HTTPError:
                pass
        st.session_state.session_id = None
        st.rerun()

# ---------------------------------------------------------------- main area
st.title("FinAssist AI — personal finance education assistant")
st.caption(
    "Ask about budgeting, retirement projections, investing concepts, or "
    "economic data. Calculations are deterministic; answers cite their sources."
)

EXAMPLES = [
    "I earn $8,000 after tax and spend $5,600 monthly. What remains?",
    "What is the difference between an ETF and a mutual fund?",
    "I have $150,000 saved and contribute $1,500 per month until retiring in 20 "
    "years. Compare growth at 4%, 7%, and 10%.",
    "What was the latest published US unemployment figure?",
    "Explain whether a bond fund can lose money.",
    "I have a $5,000 credit card balance at 22% APR and can pay $500 per month. "
    "How long until it's paid off?",
    "How much do I need to retire?",
    "Buy a stock for me.",
]


def _render_scenarios(projections: list[dict]) -> None:
    """Compare return scenarios using the figures the tool returned."""
    with st.container(border=True):
        st.subheader("🧮 Scenario comparison")
        rows, growth = [], {}
        for calc in projections:
            inputs, outputs = calc["validated_inputs"], calc["outputs"]
            label = f"{float(inputs['annual_return']):.2%} return"
            rows.append(
                {
                    "Scenario": label,
                    "Projected balance": usd(outputs["projected_balance"]),
                    "Total principal": usd(outputs["total_principal"]),
                    "Modeled growth": usd(outputs["modeled_growth"]),
                }
            )
            growth[label] = {
                point["year"]: float(point["year_end_balance"])
                for point in outputs["yearly_series"]
            }
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.line_chart(pd.DataFrame(growth), x_label="Year", y_label="Balance (USD)")
        first = projections[0]
        with st.expander("Inputs and assumptions"):
            st.markdown(
                text(
                    f"Starting balance {usd(first['validated_inputs']['starting_balance'])}, "
                    f"{usd(first['validated_inputs']['monthly_contribution'])} per month for "
                    f"{first['validated_inputs']['years']} years."
                )
            )
            for assumption in dict.fromkeys(a for c in projections for a in c["assumptions"]):
                st.markdown(f"- {text(assumption)}")


def _render_spending() -> None:
    """Summarize an uploaded synthetic CSV through the API."""
    with st.expander("Analyze sample spending (synthetic CSV)"):
        st.caption(
            "Columns: date, category, amount, transaction_type (debit or credit). "
            "Use synthetic data only. Try data/sample_transactions.csv."
        )
        upload = st.file_uploader("Transactions CSV", type="csv")
        if upload is None:
            return
        try:
            csv_text = upload.getvalue().decode("utf-8-sig")
        except UnicodeDecodeError:
            st.error("This file is not UTF-8 text. Export it as a UTF-8 CSV and try again.")
            return
        result = api_send("POST", "/api/v1/transactions/analyze", {"csv_text": csv_text})
        if result.get("_error"):
            body = result.get("body", {})
            st.error(body.get("message", "The file could not be analyzed."))
            for row in body.get("details", {}).get("row_errors", [])[:10]:
                st.markdown(f"- {text(row)}")
            return
        spent, received = st.columns(2)
        spent.metric("Total expenses", text(usd(result["total_expenses"])))
        received.metric("Total credits", text(usd(result["total_credits"])))
        categories = pd.DataFrame(result["categories"])
        if not categories.empty:
            categories["total"] = categories["total"].astype(float)
            st.bar_chart(categories, x="category", y="total", y_label="Spent (USD)")
        st.dataframe(pd.DataFrame(result["monthly"]), hide_index=True)


def _render_response(response: dict) -> None:
    """Render one ChatResponse with all evidence (spec 11)."""
    status = response.get("status", "error")
    if status == "blocked":
        st.warning(response.get("answer", ""))
        return
    if status == "clarification_required":
        st.info(response.get("answer", ""))
        return

    st.markdown(text(response.get("answer", "")))

    mode_badge = "🟡 FIXTURE data (demo)" if response.get("mode") == "demo" else "🟢 live data"
    st.caption(f"Status: {status} · {mode_badge}")

    calculations = response.get("calculations", [])
    projections = [c for c in calculations if c.get("tool_name") == "retirement_projection"]
    if len(projections) > 1:
        _render_scenarios(projections)
        calculations = [c for c in calculations if c not in projections]
    for calc in calculations:
        tool = calc.get("tool_name", "calculation")
        with st.container(border=True):
            st.subheader(f"🧮 {tool}")
            inputs_df = pd.DataFrame(
                list(calc.get("validated_inputs", {}).items()),
                columns=["Input", "Value"],
            )
            outputs = {k: v for k, v in calc.get("outputs", {}).items() if k != "yearly_series"}
            st.dataframe(
                pd.DataFrame(list(outputs.items()), columns=["Output", "Value"]),
                hide_index=True,
            )
            with st.expander("Validated inputs & assumptions"):
                st.dataframe(inputs_df, hide_index=True)
                for a in calc.get("assumptions", []):
                    st.markdown(f"- {text(a)}")
            # Growth chart from actual tool series (never LLM numbers)
            series = calc.get("outputs", {}).get("yearly_series")
            if series:
                # The API sends balances as text, which a chart would treat as labels.
                df = pd.DataFrame(series).astype({"year_end_balance": float})
                st.line_chart(df, x="year", y="year_end_balance")

    observations = response.get("data_observations", [])
    if observations:
        with st.container(border=True):
            st.subheader("📊 Market / economic observations")
            for obs in observations:
                fixture_tag = " · **FIXTURE data (labeled demo)**" if obs.get("fixture") else ""
                stale_tag = " · **may be out of date**" if obs.get("stale") else ""
                st.markdown(
                    f"- **{obs.get('series_or_symbol')}**: {obs.get('value')} "
                    f"{obs.get('unit')} — as of {obs.get('observed_at')} "
                    f"(provider: {obs.get('provider')}{fixture_tag}{stale_tag})"
                )
                st.caption(f"Source: {obs.get('source_url')}")

    citations = response.get("citations", [])
    if citations:
        with st.container(border=True):
            st.subheader("📚 Sources cited")
            for c in citations:
                eff = f" (effective {c['effective_date']})" if c.get("effective_date") else ""
                st.markdown(f"- [{c['title']}]({c['url']}){eff}")
                st.caption(text(c["excerpt"]))

    warnings = response.get("warnings", [])
    if warnings:
        for w in warnings:
            st.warning(text(w))

    with st.expander("Agents and tools used"):
        st.markdown(" → ".join(f"`{a}`" for a in response.get("agents_used", [])))


_render_spending()

cols = st.columns(2)
for i, example in enumerate(EXAMPLES):
    with cols[i % 2]:
        if st.button(example, key=f"example_{i}", width="stretch"):
            st.session_state.pending_question = example

question = st.chat_input("Ask a financial education question…")
if question:
    st.session_state.pending_question = question

# ------------------------------------------------------------- render history
for turn in st.session_state.history:
    with st.chat_message("user"):
        st.write(turn["question"])
    with st.chat_message("assistant"):
        _render_response(turn["response"])

# ------------------------------------------------------------- process new turn
pending = st.session_state.pop("pending_question", None)
if pending:
    payload = {
        "question": pending,
        "session_id": st.session_state.session_id,
        "profile_id": st.session_state.profile_id,
    }
    with st.spinner("Running the agent pipeline…"):
        response = api_send("POST", "/api/v1/chat", payload)
    if isinstance(response, dict) and not response.get("_error"):
        st.session_state.session_id = response.get("session_id")
        st.session_state.history.append({"question": pending, "response": response})
        st.rerun()
    else:
        body = response.get("body", {}) if isinstance(response, dict) else {}
        st.error(
            f"Request failed (HTTP {response.get('status_code')}): "
            f"{body.get('message', 'unknown error')}"
        )
