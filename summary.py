import sqlite3
import json
from config import DB_PATH

def generate_summary(symbol_signals=None):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # --- Summary queries ---
    c.execute("SELECT SUM(profit_loss), COUNT(*) FROM trades WHERE profit_loss IS NOT NULL ")
    total_profit, trade_count = c.fetchone()

    c.execute("SELECT COUNT(*), SUM(profit_loss) FROM trades WHERE profit_loss > 0")
    win_count, win_total = c.fetchone()

    c.execute("SELECT COUNT(*), SUM(profit_loss) FROM trades WHERE profit_loss < 0")
    loss_count, loss_total = c.fetchone()

    c.execute("SELECT symbol, MAX(profit_loss) FROM trades WHERE profit_loss IS NOT NULL")
    best_trade = c.fetchone()

    c.execute("SELECT symbol, MIN(profit_loss) FROM trades WHERE profit_loss IS NOT NULL")
    worst_trade = c.fetchone()

    c.execute("SELECT SUM(quantity) FROM trades")
    total_quantity = c.fetchone()[0]

    # Totals for invested and return
    c.execute("SELECT SUM(invested_amount) FROM trades WHERE action='BUY'")
    total_invested = c.fetchone()[0] or 0
    c.execute("SELECT SUM(return_amount) FROM trades WHERE action='SELL'")
    total_return = c.fetchone()[0] or 0

    # Holdings
    c.execute("""
        SELECT id, symbol, quantity, entry_price, peak_price, ltp, status,
               (entry_price * quantity) AS invested_value,
               (ltp - entry_price) * quantity AS profit_or_loss,
               CASE WHEN status='CLOSED' THEN 'Profit Book' ELSE 'Pending' END AS profit_status
        FROM holdings
        WHERE action <> 'REJECTED'
        ORDER BY status ASC
    """)
    holdings = c.fetchall()

    # Trade history with new fields
    c.execute("""
        SELECT symbol, action, price, quantity, timestamp,
               profit_loss, cost_per_share, invested_amount, return_amount
        FROM trades ORDER BY timestamp ASC
    """)
    trade_history = c.fetchall()

    conn.close()

    # --- Prepare chart data ---
    symbols = [h[1] for h in holdings]
    pnls = [h[8] for h in holdings]

    timestamps = []
    cumulative_pnl = []
    running_total = 0
    for sym, action, price, qty, ts, pnl, *_ in trade_history:
        running_total += (pnl or 0)
        timestamps.append(ts)
        cumulative_pnl.append(running_total)

    avg_profit = (total_profit or 0) / trade_count if trade_count else 0
    win_rate = (win_count or 0) / trade_count * 100 if trade_count else 0

    labels_json = json.dumps(symbols)
    pnls_json = json.dumps(pnls)
    timestamps_json = json.dumps(timestamps)
    cumulative_json = json.dumps(cumulative_pnl)
    colors_json = json.dumps(["#27ae60" if v >= 0 else "#c0392b" for v in pnls])

    # --- Build HTML dashboard ---
    html = f"""
    <html>
    <head>
        <title>Trading Dashboard</title>
        <meta http-equiv="refresh" content="60">
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <style>
            body {{
                font-family: 'Segoe UI', Arial, sans-serif;
                margin: 20px;
                background-color: #f4f6f9;
                color: #2c3e50;
            }}
            h1, h2 {{
                color: #2c3e50;
                text-align: center;
            }}
            table {{
                border-collapse: collapse;
                width: 95%;
                margin: 20px auto;
                box-shadow: 0 2px 6px rgba(0,0,0,0.1);
            }}
            th, td {{
                border: 1px solid #ddd;
                padding: 10px;
                text-align: center;
            }}
            th {{
                background-color: #34495e;
                color: white;
            }}
            tr:nth-child(even) {{ background-color: #f9f9f9; }}
            .positive {{ color: #27ae60; font-weight: bold; }}
            .negative {{ color: #c0392b; font-weight: bold; }}
            .neutral {{ color: #555; }}
            .dashboard {{ display: flex; flex-direction: column; align-items: center; }}
            canvas {{ max-width: 900px; margin: 30px auto; }}
        </style>
    </head>
    <body>
        <div class="dashboard">
            <h1>📈 Trading Dashboard</h1>

            <!-- Summary Table -->
            <table>
                <tr><th>Total Trades</th><th>Total Qty</th><th>Total Invested</th><th>Total Return</th><th>Total P&L</th><th>Avg P&L</th><th>Win Rate</th></tr>
                <tr>
                    <td>{trade_count or 0}</td>
                    <td>{total_quantity or 0}</td>
                    <td>₹{total_invested:.2f}</td>
                    <td>₹{total_return:.2f}</td>
                    <td class="{ 'positive' if (total_profit or 0) >= 0 else 'negative' }">₹{(total_profit or 0):.2f}</td>
                    <td class="{ 'positive' if avg_profit >= 0 else 'negative' }">₹{avg_profit:.2f}</td>
                    <td>{win_rate:.2f}%</td>
                </tr>
            </table>

            <!-- Holdings Table -->
            <h2>📊 Holdings Report</h2>
            <table>
                <tr><th>ID</th><th>Symbol</th><th>Qty</th><th>Entry</th><th>Peak</th><th>LTP</th><th>Invested</th><th>P&L</th><th>Status</th></tr>
    """
    for h in holdings:
        html += f"""
                <tr>
                    <td>{h[0]}</td>
                    <td>{h[1]}</td>
                    <td>{h[2]}</td>
                    <td>₹{h[3]:.2f}</td>
                    <td>₹{h[4]:.2f}</td>
                    <td>₹{h[5]:.2f}</td>
                    <td>₹{h[7]:.2f}</td>
                    <td class="{ 'positive' if h[8] >= 0 else 'negative' }">₹{h[8]:.2f}</td>
                    <td>{h[9]}</td>
                </tr>
        """
    html += "</table>"

    # Trade History Table
    html += """
    <h2>📜 Trade History</h2>
    <table>
      <tr><th>Symbol</th><th>Action</th><th>Price</th><th>Qty</th><th>Cost/Share</th><th>Invested</th><th>Return</th><th>P&L</th><th>Timestamp</th></tr>
    """
    for sym, action, price, qty, ts, pnl, cps, invested, returned in trade_history:
        html += f"""
        <tr>
          <td>{sym}</td>
          <td>{action}</td>
          <td>₹{price:.2f}</td>
          <td>{qty}</td>
          <td>₹{(cps or 0):.2f}</td>
          <td>{'₹'+format(invested, '.2f') if invested else '-'}</td>
          <td>{'₹'+format(returned, '.2f') if returned else '-'}</td>
          <td class="{ 'positive' if (pnl or 0) >= 0 else 'negative' }">₹{(pnl or 0):.2f}</td>
          <td>{ts}</td>
        </tr>
        """
    html += "</table>"

    # Signal summary
    if symbol_signals:
        html += "<h2>📊 Signal Summary</h2><table><tr><th>Symbol</th><th>Signal</th></tr>"
        for symbol, signal in symbol_signals.items():
            css_class = "positive" if signal == "BUY" else "negative" if signal == "SELL" else "neutral"
            html += f"<tr><td>{symbol}</td><td class='{css_class}'>{signal}</td></tr>"
        html += "</table>"

    # Chart.js P&L chart + Equity curve
    html += f"""
        <h2>📊 Profit/Loss Chart</h2>
        <canvas id="pnlChart"></canvas>
        <h2>📈 Equity Curve (Cumulative P&L)</h2>
        <canvas id="equityCurve"></canvas>

        <script>
            const pnlLabels = {labels_json};
            const pnlData = {pnls_json};
            const pnlColors = {colors_json};

            const ctx1 = document.getElementById('pnlChart').getContext('2d');
            new Chart(ctx1, {{
                type: 'bar',
                data: {{
                    labels: pnlLabels,
                    datasets: [{{ label: 'Profit/Loss (₹)', data: pnlData, backgroundColor: pnlColors }}]
                }},
                options: {{ responsive: true }}
            }});

            const eqLabels = {timestamps_json};
            const eqData = {cumulative_json};
            const ctx2 = document.getElementById('equityCurve').getContext('2d');
            new Chart(ctx2, {{
                type: 'line',
                data: {{
                    labels: eqLabels,
                    datasets: [{{ label: 'Cumulative P&L (₹)', data: eqData, borderColor: '#2980b9', fill: false }}]
                }},
                options: {{ responsive: true }}
            }});
        </script>
    """

    html += "</div></body></html>"
    return html
