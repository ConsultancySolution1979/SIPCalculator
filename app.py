import streamlit as st
import pandas as pd
import datetime
from dateutil.relativedelta import relativedelta

class SIPCalculator:
    """
    Financial engine to handle Initial, SIP, and irregular Additional investments.
    """
    def __init__(self, rates_list, period_years):
        # rates_list is a list of annual percentage returns for each year
        self.rates = [r / 100 for r in rates_list]
        self.years = period_years
        self.start_date = datetime.date.today()
        self.end_date = self.start_date + relativedelta(years=period_years)
        self.cash_flows = []
        
        # Results container
        self.results = {
            "Initial Investment": {"invested": 0.0, "value": 0.0},
            "Periodic SIP": {"invested": 0.0, "value": 0.0},
            "Additional Top-ups": {"invested": 0.0, "value": 0.0}
        }

    def calculate_initial(self, amount):
        if amount <= 0: return
        self.cash_flows.append((self.start_date, -amount))
        fv = amount
        for r in self.rates:
            fv *= ((1 + r / 12) ** 12)
        self.results["Initial Investment"] = {"invested": amount, "value": fv}

    def calculate_periodic(self, amount, frequency):
        if amount <= 0: return
        freq_map = {'Monthly': 12, 'Quarterly': 4, 'Half-Yearly': 2}
        n = freq_map[frequency]
        total_periods = int(self.years * n)
        
        # Record individual cash flows for XIRR
        months_step = 12 // n
        for i in range(total_periods):
            p_date = self.start_date + relativedelta(months=i * months_step)
            self.cash_flows.append((p_date, -amount))

        # Growth calculation with variable rates
        fv = 0.0
        for i in range(total_periods):
            installment_val = amount
            start_month = i * months_step
            for m in range(start_month, self.years * 12):
                year_idx = min(m // 12, len(self.rates) - 1)
                installment_val *= (1 + self.rates[year_idx] / 12)
            fv += installment_val
        self.results["Periodic SIP"] = {"invested": amount * total_periods, "value": fv}

    def calculate_additional(self, additions_list):
        total_invested = 0.0
        total_value = 0.0
        
        for item in additions_list:
            amt = item['amount']
            start_date = item['date']
            
            if item['type'] == "One-time":
                months_remaining = (self.end_date.year - start_date.year) * 12 + (self.end_date.month - start_date.month)
                if months_remaining > 0:
                    self.cash_flows.append((start_date, -amt))
                    total_invested += amt
                    val = amt
                    total_months = self.years * 12
                    for m in range(total_months - months_remaining, total_months):
                        year_idx = min(m // 12, len(self.rates) - 1)
                        val *= (1 + self.rates[year_idx] / 12)
                    total_value += val
            else: 
                temp_date = start_date
                while temp_date < self.end_date:
                    months_remaining = (self.end_date.year - temp_date.year) * 12 + (self.end_date.month - temp_date.month)
                    if months_remaining > 0:
                        self.cash_flows.append((temp_date, -amt))
                        total_invested += amt
                        val = amt
                        total_months = self.years * 12
                        for m in range(total_months - months_remaining, total_months):
                            year_idx = min(m // 12, len(self.rates) - 1)
                            val *= (1 + self.rates[year_idx] / 12)
                        total_value += val
                    temp_date += relativedelta(years=1)
                    
        self.results["Additional Top-ups"] = {"invested": total_invested, "value": total_value}

    def get_schedule(self, additions_list, sip_amt, sip_freq):
        freq_map = {'Monthly': 1, 'Quarterly': 3, 'Half-Yearly': 6}
        gap = freq_map[sip_freq]

        initial_cash = self.results["Initial Investment"]["invested"]
        current_value = initial_cash
        cum_invested = initial_cash

        # Include Year 0 to account for the initial lump sum investment
        schedule_data = [[0, 0.0, 0.0, initial_cash, cum_invested, 0.0, current_value]]

        for y in range(1, self.years + 1):
            year_sip = 0.0
            year_topup = 0.0
            annual_rate = self.rates[y-1]
            
            for m in range(1, 13):
                abs_month = ((y - 1) * 12) + m
                
                # 1. SIP Contribution
                sip_this_month = 0.0
                if (abs_month - 1) % gap == 0:
                    sip_this_month = sip_amt
                
                # 2. Top-up Contribution
                topup_this_month = 0.0
                target_date = self.start_date + relativedelta(years=y-1, months=m-1)
                for item in additions_list:
                    if item['type'] == "One-time":
                        if item['date'].year == target_date.year and item['date'].month == target_date.month:
                            topup_this_month += item['amount']
                    else: # Recurring Yearly
                        if item['date'].month == target_date.month and target_date >= item['date']:
                            topup_this_month += item['amount']
                
                # 3. Apply Investment and Growth (Annuity Due logic)
                monthly_inv = sip_this_month + topup_this_month
                current_value = (current_value + monthly_inv) * (1 + annual_rate / 12)
                cum_invested += monthly_inv
                year_sip += sip_this_month
                year_topup += topup_this_month

            schedule_data.append([y, year_sip, year_topup, year_sip + year_topup, cum_invested, annual_rate * 100, current_value])
            
        return pd.DataFrame(schedule_data, columns=["Year", "Regular SIP", "Addl. Investment", "Total Year Inv.", "Running Actual Inv.", "Rate Applied (%)", "Portfolio Value"])

    def _calculate_xirr(self, cash_flows):
        if not cash_flows: return 0.0
        
        # Time from first investment in years
        d0 = cash_flows[0][0]
        flows = [((cf[0] - d0).days / 365.25, cf[1]) for cf in cash_flows]
        
        def f(r):
            return sum(amt / ((1 + r) ** t) for t, amt in flows)
        
        def df(r):
            return sum(-t * amt / ((1 + r) ** (t + 1)) for t, amt in flows)
        
        # Newton-Raphson root finding
        rate = 0.1
        for _ in range(100):
            try:
                fr = f(rate)
                dfr = df(rate)
                if dfr == 0: break
                new_rate = rate - fr / dfr
                if abs(new_rate - rate) < 1e-7:
                    return new_rate * 100
                rate = new_rate
            except (ZeroDivisionError, OverflowError):
                break
        return rate * 100

    def get_summary(self):
        total_invested = sum(res["invested"] for res in self.results.values())
        total_value = sum(res["value"] for res in self.results.values())
        
        cagr = ((total_value / total_invested) ** (1 / self.years) - 1) * 100 if total_invested > 0 else 0
        
        # XIRR Calculation: All outflows (negative) + Final Maturity (positive)
        xirr_flows = self.cash_flows + [(self.end_date, total_value)]
        xirr_val = self._calculate_xirr(xirr_flows)
            
        return total_invested, total_value, cagr, xirr_val

# --- Streamlit Interface ---
st.set_page_config(page_title="Custom SIP Calculator", layout="wide")
st.title("📊 Multi-Tier SIP & Wealth Calculator")

with st.sidebar:
    st.header("1. Global Strategy")
    period = st.number_input("Duration (Years)", min_value=1, value=15)
    
    target_return = st.number_input("Target Annual Return (%)", value=12.0, step=0.1)
    active_rates = [target_return] * period

    st.header("2. Primary Capital")
    initial_amt = st.number_input("Initial Investment", value=50000)
    sip_amt = st.number_input("Recurring SIP Amount", value=5000)
    sip_freq = st.selectbox("Frequency", ["Monthly", "Quarterly", "Half-Yearly"])

# --- Additional Investment Management ---
st.subheader("3. Additional Investments (Non-recurring or Top-ups)")
if 'extra_funds' not in st.session_state:
    st.session_state.extra_funds = []

c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
with c1: add_amt = st.number_input("Top-up Amount", value=10000, key="val")
with c2: add_date = st.date_input("Investment Date", key="dt")
with c3: add_type = st.selectbox("Investment Mode", ["One-time", "Recurring (Yearly)"], key="mode")
with c4: 
    if st.button("Add to Plan"):
        st.session_state.extra_funds.append({"amount": add_amt, "date": add_date, "type": add_type})

if st.session_state.extra_funds:
    st.write("Current Top-up Schedule:")
    st.dataframe(pd.DataFrame(st.session_state.extra_funds), use_container_width=True)
    if st.button("Clear All Top-ups"):
        st.session_state.extra_funds = []
        st.rerun()

# --- Calculation Execution ---
engine = SIPCalculator(active_rates, period)
engine.calculate_initial(initial_amt)
engine.calculate_periodic(sip_amt, sip_freq)
engine.calculate_additional(st.session_state.extra_funds)

schedule_df = engine.get_schedule(st.session_state.extra_funds, sip_amt, sip_freq)
total_invested, total_value, cagr, xirr = engine.get_summary()

# --- Outputs ---
st.divider()
col_a, col_b, col_c, col_d = st.columns(4)
col_a.metric("Total Actual Invested", f"{total_invested:,.0f}")
col_b.metric("Total Maturity Value", f"{total_value:,.0f}")
col_c.metric("CAGR %", f"{cagr:.2f}%")
col_d.metric("XIRR %", f"{xirr:.2f}%")

st.subheader("Breakdown of Performance")
breakdown_df = pd.DataFrame(engine.results).T
breakdown_df.columns = ["Principal Invested", "Expected Value"]
st.table(breakdown_df.style.format("{:,.2f}"))

st.subheader("Year-on-Year Investment Schedule")
st.dataframe(schedule_df.style.format({
    "Regular SIP": "{:,.0f}", "Addl. Investment": "{:,.0f}", "Total Year Inv.": "{:,.0f}", "Running Actual Inv.": "{:,.0f}", "Rate Applied (%)": "{:.2f}%", "Portfolio Value": "{:,.0f}"
}), use_container_width=True)
