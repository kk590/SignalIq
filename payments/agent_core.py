"""SignalIQ Streamlit main — Lösung payment gate + multi-agent UI (no Keygen).

Phone login: local grant + Lösung PAID lookup by phone.
LLM: OpenRouter (OPENROUTER_API_KEY).
"""
from __future__ import annotations

import os
import socket
import ssl
import time
from datetime import datetime

import requests
import streamlit as st
from duckduckgo_search import DDGS

from payments.client import create_checkout, find_paid_by_phone, poll_status
from payments.entitlements import active_grant, grant_access, normalize_phone, summary_for
from payments.pricing import TIERS, get_tier

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

UPI_ID = (os.environ.get("SIGNALIQ_UPI_ID") or os.environ.get("UPI_ID") or "").strip()
UPI_NAME = (os.environ.get("SIGNALIQ_UPI_NAME") or os.environ.get("UPI_NAME") or "SignalIQ").strip()


def get_openrouter_key() -> str:
    try:
        for name in ("OPENROUTER_API_KEY", "OPENROUTER_KEY"):
            key = st.secrets.get(name, "")
            if key:
                return key
    except Exception:
        pass
    for name in ("OPENROUTER_API_KEY", "OPENROUTER_KEY"):
        key = os.environ.get(name, "")
        if key:
            return key
    try:
        for path in [".streamlit/secrets.toml", "secrets.toml"]:
            if os.path.exists(path):
                with open(path) as f:
                    for line in f:
                        if "OPENROUTER_API_KEY" in line or "OPENROUTER_KEY" in line:
                            return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


OPENROUTER_KEY = get_openrouter_key()


class LLM:
    ROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
    MODELS = {
        "Llama 3.3 70B (Best)": "meta-llama/llama-3.3-70b-instruct",
        "Qwen 2.5 72B (Smart)": "qwen/qwen-2.5-72b-instruct",
        "Mistral Small (Fast)": "mistralai/mistral-small-24b-instruct-2501",
        "GPT-4o mini (Fast)": "openai/gpt-4o-mini",
        "Claude 3.5 Haiku": "anthropic/claude-3.5-haiku",
    }
    TOKEN_HELP = (
        "**How to fix — set an OpenRouter API key:**\n\n"
        "1. Go to **https://openrouter.ai/keys**\n"
        "2. Create a key and copy it\n"
        "3. Set `OPENROUTER_API_KEY` in Render env / Streamlit secrets\n"
        "4. Restart the app\n\n"
        "Optional: set `OPENROUTER_SITE_URL` and `OPENROUTER_APP_NAME` for rankings."
    )

    def __init__(self, api_key, model_id="meta-llama/llama-3.3-70b-instruct"):
        self.api_key = api_key
        self.model = model_id

    def call(self, prompt: str, max_new_tokens: int = 1500) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.environ.get("OPENROUTER_SITE_URL", "https://signaliq.app"),
            "X-Title": os.environ.get("OPENROUTER_APP_NAME", "SignalIQ"),
        }
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_new_tokens,
            "temperature": 0.7,
        }
        for attempt in range(2):
            try:
                resp = requests.post(
                    self.ROUTER_URL, headers=headers, json=payload, timeout=120
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return data["choices"][0]["message"]["content"].strip()
                if resp.status_code == 503 and attempt == 0:
                    time.sleep(10)
                    continue
                code = resp.status_code
                hints = {
                    401: "❌ Invalid or expired OpenRouter API key.\n\n" + self.TOKEN_HELP,
                    402: "❌ Payment required. Add credits at https://openrouter.ai/settings/credits",
                    403: "❌ Permission denied for this model/key.\n\n" + self.TOKEN_HELP,
                    404: f"❌ Model `{self.model}` not found on OpenRouter.",
                    429: "⏳ Rate-limit hit. Wait 60 s and try again.",
                    503: "⏳ Provider busy — try again in 30 s.",
                }
                return hints.get(code, f"❌ HTTP {code}: {resp.text[:300]}")
            except requests.exceptions.Timeout:
                if attempt == 0:
                    continue
                return "❌ Request timed out. Please try again."
            except Exception as e:
                return f"❌ Unexpected error: {e}"
        return "⏳ Provider busy — try again in 30 s."


class SSLTool:
    name = "SSL Inspector"

    def run(self, target: str) -> str:
        hostname = target.replace("https://", "").replace("http://", "").split("/")[0]
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((hostname, 443), timeout=5) as sock:
                with ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
                    cert = ssock.getpeercert()
                    return f"✅ SSL VALID for {hostname}. Issuer: {cert.get('issuer', 'Unknown')}"
        except ssl.SSLCertVerificationError:
            return f"❌ SSL verification FAILED for {hostname}"
        except socket.timeout:
            return f"❌ Connection timed out for {hostname}"
        except Exception as e:
            return f"❌ SSL error: {e}"


class SearchTool:
    name = "Web Search"

    def run(self, target: str) -> str:
        try:
            results = DDGS().text(target, max_results=5)
            if not results:
                return "No results found."
            lines = []
            for i, r in enumerate(results, 1):
                lines.append(
                    f"{i}. {r.get('title', '')}\n"
                    f"   URL: {r.get('href', '')}\n"
                    f"   Info: {r.get('body', '')[:150]}"
                )
            return "\n\n".join(lines)
        except Exception as e:
            return f"❌ Search error: {e}"


class ScraperTool:
    name = "Web Scraper"

    def run(self, target: str) -> str:
        try:
            resp = requests.get(target, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            low = resp.text.lower()
            checks = {
                "React": ["react", "reactdom"],
                "Vue.js": ["vue.js", "vue.min"],
                "Angular": ["angular", "ng-app"],
                "Next.js": ["__next", "next.js"],
                "WordPress": ["wp-content", "wordpress"],
                "Shopify": ["shopify", "cdn.shopify"],
                "Bootstrap": ["bootstrap"],
                "Tailwind CSS": ["tailwind"],
                "jQuery": ["jquery"],
            }
            tech = [n for n, kws in checks.items() if any(k in low for k in kws)]
            tech_str = ", ".join(tech) if tech else "Standard HTML/CSS/JS"
            return (
                f"✅ Scraped {target}\n"
                f"📦 Tech Stack: {tech_str}\n\n"
                f"Source Preview:\n{resp.text[:2500]}"
            )
        except Exception as e:
            return f"❌ Scrape error: {e}"


class Agent:
    def __init__(
        self, role, goal, backstory, llm, tools=None, verbose=True, allow_delegation=False
    ):
        self.role = role
        self.goal = goal
        self.backstory = backstory
        self.llm = llm
        self.tools = tools or []
        self.verbose = verbose
        self.allow_delegation = allow_delegation

    def execute(self, task_description: str, context: str = "") -> str:
        tool_output = ""
        for tool in self.tools:
            tool_output += f"\n[{tool.name} output]\n{tool.run(task_description)}\n"
        prompt = (
            f"You are the {self.role}.\n"
            f"Background: {self.backstory}\n"
            f"Goal: {self.goal}\n\n"
        )
        if context:
            prompt += f"Context from previous agents:\n{context}\n\n"
        if tool_output:
            prompt += f"Tool results:\n{tool_output}\n\n"
        prompt += f"Task: {task_description}\n\nProvide a detailed, professional response."
        return self.llm.call(prompt)


class Task:
    def __init__(self, description, agent, expected_output=""):
        self.description = description
        self.agent = agent
        self.expected_output = expected_output


class MultiAgentSystem:
    def __init__(self, agents, tasks, verbose=True, process=None):
        self.agents = agents
        self.tasks = tasks
        self.verbose = verbose

    def kickoff(self) -> str:
        context = ""
        last_result = ""
        for task in self.tasks:
            agent = task.agent
            if self.verbose:
                st.write(f"  👤 **{agent.role}** is working…")
            result = agent.execute(task.description, context=context)
            context += f"\n--- {agent.role} output ---\n{result}\n"
            last_result = result
            if self.verbose:
                st.write(f"  ✅ **{agent.role}** finished.")
        return last_result


def run_multi_agent_system(mode, target, llm):
    ssl_tool = SSLTool()
    search_tool = SearchTool()
    scrape_tool = ScraperTool()

    ceo = Agent(
        role="CEO",
        goal="Oversee operations and ensure quality results",
        backstory="You are the strategic leader.",
        verbose=True,
        llm=llm,
        allow_delegation=True,
    )
    lead_scout = Agent(
        role="Lead Scout",
        goal="Find high-quality business leads",
        backstory="You find relevant businesses online.",
        tools=[search_tool],
        verbose=True,
        llm=llm,
    )
    manager_tech = Agent(
        role="CTO",
        goal="Audit technical infrastructure",
        backstory="You analyze websites and technology.",
        tools=[scrape_tool, ssl_tool],
        verbose=True,
        llm=llm,
    )

    if mode == "lead_gen":
        task1 = Task(
            description=(
                f"Search the web and find 5 businesses in this niche: '{target}'. "
                f"For each business list the name, URL, and a short description."
            ),
            agent=lead_scout,
            expected_output="A list of 5 businesses with name, URL, and description.",
        )
        task2 = Task(
            description=(
                "Review the leads found by the Lead Scout. "
                "Rank them by potential and explain why each is a good lead."
            ),
            agent=ceo,
            expected_output="A ranked list of leads with strategic reasoning.",
        )
        system = MultiAgentSystem(
            agents=[ceo, lead_scout], tasks=[task1, task2], verbose=True
        )
    else:
        task1 = Task(
            description=(
                f"Audit this website: {target}. "
                f"Use the Web Scraper to analyze its code and the SSL Inspector to check its certificate. "
                f"Report your findings in detail."
            ),
            agent=manager_tech,
            expected_output="A technical audit report covering tech stack and SSL status.",
        )
        task2 = Task(
            description=(
                "Review the CTO's audit findings. "
                "Write an executive summary with actionable recommendations."
            ),
            agent=ceo,
            expected_output="An executive summary with actionable recommendations.",
        )
        system = MultiAgentSystem(
            agents=[ceo, manager_tech], tasks=[task1, task2], verbose=True
        )

    return system.kickoff()


def _init_session():
    defaults = {
        "plan_active": False,
        "paid_until": None,
        "tier": "",
        "interval": "",
        "txn_id": "",
        "customer_phone": "",
        "customer_email": "",
        "customer_name": "",
        "checkout_txn": "",
        "checkout_amount": 0,
        "checkout_tier": "",
        "checkout_interval": "",
        "checkout_method": "upi",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _refresh_entitlement():
    phone = st.session_state.get("customer_phone") or ""
    email = st.session_state.get("customer_email") or ""
    txn = st.session_state.get("txn_id") or st.session_state.get("checkout_txn") or ""
    s = summary_for(phone=phone, email=email, txn_id=txn)
    st.session_state.plan_active = bool(s.get("can_use"))
    st.session_state.paid_until = s.get("paid_until")
    st.session_state.tier = s.get("tier") or ""
    st.session_state.interval = s.get("interval") or ""
    if s.get("txn_id"):
        st.session_state.txn_id = s["txn_id"]


def _activate_from_paid(pay: dict, phone: str, email: str, name: str) -> None:
    txn = st.session_state.get("checkout_txn") or st.session_state.get("txn_id") or pay.get("txn_id") or ""
    if not txn:
        return
    grant_access(
        txn_id=str(txn),
        interval=str(pay.get("interval") or st.session_state.get("checkout_interval") or "month"),
        tier=str(pay.get("tier") or st.session_state.get("checkout_tier") or ""),
        phone=normalize_phone(phone) or phone.strip(),
        email=email.strip().lower(),
        name=name.strip(),
        amount=float(pay.get("amount") or st.session_state.get("checkout_amount") or 0),
        method=str(pay.get("method") or st.session_state.get("checkout_method") or "upi"),
        paid_until=pay.get("paid_until"),
        status="PAID",
    )


def render_checkout():
    st.title("⚡ SignalIQ")
    st.caption("Lead intelligence + website audit — multi-agent SaaS")

    st.subheader("Choose a plan")
    cols = st.columns(len(TIERS))
    selected = st.session_state.get("checkout_tier") or "Pro"
    interval = st.radio("Billing", ["month", "year"], horizontal=True, key="bill_interval")
    for col, tier in zip(cols, TIERS):
        with col:
            price = tier.amount(interval)
            label = f"**{tier.name}**\n\n₹{price:,} / {interval}"
            if st.button(label, key=f"pick_{tier.name}", use_container_width=True):
                st.session_state.checkout_tier = tier.name
                selected = tier.name
            if tier.highlighted:
                st.caption("Popular")
            st.caption(tier.description)
            for f in tier.features:
                st.write(f"• {f}")

    selected = st.session_state.get("checkout_tier") or selected
    plan = get_tier(selected) or get_tier("Pro")

    st.markdown("---")
    st.subheader("Your details")
    name = st.text_input("Name", value=st.session_state.get("customer_name") or "")
    phone = st.text_input("Phone (required)", value=st.session_state.get("customer_phone") or "")
    email = st.text_input("Email (optional)", value=st.session_state.get("customer_email") or "")
    method = st.radio("Pay with", ["UPI", "Cash"], horizontal=True)
    method_key = "cash" if method == "Cash" else "upi"

    if st.session_state.get("checkout_txn"):
        st.info(
            f"Pending checkout **{st.session_state.checkout_txn}** · "
            f"₹{st.session_state.checkout_amount:,} · {st.session_state.checkout_tier} / "
            f"{st.session_state.checkout_interval}"
        )
        if method_key == "upi" and UPI_ID:
            st.code(f"UPI: {UPI_ID}\nName: {UPI_NAME}\nAmount: ₹{st.session_state.checkout_amount}")
            st.caption("Pay the amount and use the txn id (or phone) as UPI note if asked.")
        elif method_key == "cash":
            st.warning("Cash: pay the team, then they mark this paid in Lösung.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("I've paid — check status", type="primary"):
                data = poll_status(st.session_state.checkout_txn)
                pay = data.get("payment") if isinstance(data.get("payment"), dict) else data
                status = str((pay or {}).get("status") or data.get("status") or "").upper()
                if status == "PAID":
                    phone_n = normalize_phone(phone) or phone.strip()
                    st.session_state.customer_phone = phone_n
                    st.session_state.customer_email = email.strip().lower()
                    st.session_state.customer_name = name.strip()
                    st.session_state.txn_id = st.session_state.checkout_txn
                    try:
                        _activate_from_paid(pay or {}, phone_n, email, name)
                    except Exception as ge:
                        st.error(f"Could not activate plan locally: {ge}")
                    _refresh_entitlement()
                    if st.session_state.plan_active:
                        st.success("Payment confirmed — unlocking…")
                        st.rerun()
                    else:
                        st.warning("Payment is PAID in Lösung, but local plan did not activate. Try Log in with phone.")
                elif status == "CANCELLED":
                    st.error("This checkout was cancelled.")
                else:
                    st.warning("Still pending. Lösung admin marks paid after matching UPI/cash.")
        with c2:
            if st.button("Start a new checkout"):
                st.session_state.checkout_txn = ""
                st.rerun()
        return

    if st.button("Continue to pay", type="primary", disabled=not phone.strip()):
        try:
            result = create_checkout(
                name=name.strip() or phone.strip(),
                phone=phone.strip(),
                email=email.strip(),
                tier=plan.name,
                interval=interval,
                method=method_key,
                upi_note=phone.strip(),
            )
            st.session_state.checkout_txn = result["txn_id"]
            st.session_state.checkout_amount = result["amount"]
            st.session_state.checkout_tier = result["tier"]
            st.session_state.checkout_interval = result["interval"]
            st.session_state.checkout_method = result["method"]
            st.session_state.customer_phone = normalize_phone(phone) or phone.strip()
            st.session_state.customer_email = email.strip().lower()
            st.session_state.customer_name = name.strip()
            st.rerun()
        except Exception as e:
            st.error(f"Checkout failed: {e}")

    st.markdown("---")
    st.subheader("Already paid? Log in with phone")
    st.caption("Enter the phone used at checkout. Unlocks if Lösung has a PAID SignalIQ plan for it.")
    restore_phone = st.text_input("Phone number", key="restore_phone", placeholder="9876543210")
    if st.button("Log in with phone", type="primary") and restore_phone.strip():
        phone_in = normalize_phone(restore_phone) or restore_phone.strip()
        st.session_state.customer_phone = phone_in
        _refresh_entitlement()
        if st.session_state.plan_active:
            st.success("Access restored.")
            st.rerun()
            return

        unlocked = False
        txn = st.session_state.get("checkout_txn") or st.session_state.get("txn_id") or ""
        if txn:
            data = poll_status(txn)
            pay = data.get("payment") if isinstance(data.get("payment"), dict) else data
            status = str((pay or {}).get("status") or data.get("status") or "").upper()
            if status == "PAID":
                try:
                    _activate_from_paid(pay or {}, phone_in, email, name)
                    unlocked = True
                except Exception as ge:
                    st.error(f"Could not activate plan: {ge}")

        if not unlocked:
            try:
                data = find_paid_by_phone(phone_in)
            except Exception as e:
                data = {"ok": False, "message": str(e)}
            pay = data if isinstance(data, dict) else {}
            status = str(pay.get("status") or "").upper()
            if pay.get("ok") is not False and status == "PAID" and pay.get("txn_id"):
                st.session_state.checkout_txn = str(pay["txn_id"])
                st.session_state.txn_id = str(pay["txn_id"])
                st.session_state.checkout_tier = str(pay.get("tier") or "")
                st.session_state.checkout_interval = str(pay.get("interval") or "month")
                st.session_state.checkout_amount = float(pay.get("amount") or 0)
                st.session_state.checkout_method = str(pay.get("method") or "upi")
                st.session_state.customer_email = str(pay.get("email") or "")
                st.session_state.customer_name = str(pay.get("name") or "")
                try:
                    _activate_from_paid(pay, phone_in, st.session_state.customer_email, st.session_state.customer_name)
                    unlocked = True
                except Exception as ge:
                    st.error(f"Could not activate plan: {ge}")
            elif pay.get("ok") is False and "not set" in str(pay.get("message") or "").lower():
                st.error("SAAS_ADMIN_URL is not configured on the server.")
                return

        _refresh_entitlement()
        if st.session_state.plan_active or unlocked:
            st.success("Logged in — unlocking…")
            st.rerun()
        else:
            st.warning(
                "No PAID SignalIQ plan found for that phone in Lösung. "
                "Use the same number from checkout, or complete payment and Mark paid first."
            )


def render_agent_ui():
    with st.sidebar.expander("🤖 AI Status", expanded=True):
        if OPENROUTER_KEY:
            st.success("✅ OpenRouter Connected")
            st.caption(f"Key: …{OPENROUTER_KEY[-6:]}")
        else:
            st.error("❌ OPENROUTER_API_KEY not found")

    with st.sidebar.expander("💳 Plan", expanded=True):
        st.write(f"**{st.session_state.tier or '—'}** · {st.session_state.interval or '—'}")
        if st.session_state.paid_until:
            st.caption(f"Until {st.session_state.paid_until}")
        if st.button("Refresh plan status"):
            _refresh_entitlement()
            st.rerun()
        if st.button("Sign out plan"):
            for k in (
                "plan_active",
                "paid_until",
                "tier",
                "interval",
                "txn_id",
                "checkout_txn",
            ):
                st.session_state[k] = False if k == "plan_active" else ("" if k != "paid_until" else None)
            st.rerun()

    if not OPENROUTER_KEY:
        st.error("🚫 OPENROUTER_API_KEY is missing!")
        st.markdown(LLM.TOKEN_HELP)
        st.stop()

    st.sidebar.title("⚙️ System Controls")
    model_choice = st.sidebar.selectbox("AI Model:", list(LLM.MODELS.keys()))
    llm = LLM(api_key=OPENROUTER_KEY, model_id=LLM.MODELS[model_choice])

    mode = st.sidebar.radio("Operation Mode:", ["Deep Audit", "Lead Hunter"])
    with st.sidebar.expander("👥 Active Agents"):
        st.write("👔 **CEO** — Strategic oversight")
        if mode == "Lead Hunter":
            st.write("🔍 **Lead Scout** — Web Search")
        else:
            st.write("💻 **CTO** — Web Scraper + SSL Inspector")

    st.title(f"⚡ Signal IQ Multi-Agent System: {mode}")
    if mode == "Deep Audit":
        st.info("Agents: **CEO + CTO** will audit security and tech stack.")
        target = st.text_input("Target URL:", placeholder="https://example.com")
    else:
        st.info("Agents: **CEO + Lead Scout** will find and rank businesses.")
        target = st.text_input("Target Niche:", placeholder="Gyms in London")

    if st.button("🚀 Deploy Multi-Agent System", type="primary", disabled=not target):
        st.markdown("---")
        st.subheader("🤖 Multi-Agent System Executing…")
        with st.status("Agents working…", expanded=True) as status:
            st.write(f"🎯 Target: {target}")
            st.write(f"🤖 Model: {model_choice}")
            st.write(f"👥 Agents: CEO + {'Lead Scout' if 'Hunter' in mode else 'CTO'}")
            try:
                result = run_multi_agent_system(
                    "lead_gen" if "Hunter" in mode else "audit", target, llm
                )
                status.update(
                    label="✅ Multi-Agent System Complete!", state="complete", expanded=False
                )
            except Exception as e:
                import traceback

                status.update(label="❌ Error", state="error")
                st.error(str(e))
                st.code(traceback.format_exc())
                result = None

        if result:
            if result.startswith("❌") or result.startswith("⏳"):
                st.warning(result)
            else:
                st.success("✅ Analysis Complete!")
                st.markdown("---")
                st.markdown("## 📋 Final Report")
                st.markdown(result)
                st.download_button(
                    "📥 Download Report",
                    result,
                    f"signaliq_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                    "text/plain",
                )


def main():
    st.set_page_config(page_title="Signal IQ Pro", page_icon="⚡", layout="wide")
    _init_session()
    if not st.session_state.plan_active:
        _refresh_entitlement()
    if not st.session_state.plan_active:
        render_checkout()
        st.stop()
    render_agent_ui()


if __name__ == "__main__":
    main()
