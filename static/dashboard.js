async function fetchJSON(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`Request failed: ${res.status}`);
    return res.json();
}

function formatCurrency(v) {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(v || 0);
}

async function loadDashboard() {
    try {
        const [summary, byCat, trends, recurring, txns] = await Promise.all([
            fetchJSON('/api/summary'),
            fetchJSON('/api/category_spend'),
            fetchJSON('/api/monthly_trends'),
            fetchJSON('/api/recurring'),
            fetchJSON('/api/transactions'),
        ]);

        // Summary
        const s = document.getElementById('summary');
        if (s) {
            if (summary.count === 0) {
                s.innerHTML = '<p class="muted">No transactions found. Upload a statement to see summary.</p>';
            } else {
                s.innerHTML = `
                    <div style="display:flex; gap:24px; flex-wrap:wrap; margin-top:16px;">
                        <div>
                            <div class="muted" style="font-size:12px; margin-bottom:4px;">Income</div>
                            <div style="font-size:24px; font-weight:700; color:#10b981;">${formatCurrency(summary.income)}</div>
                        </div>
                        <div>
                            <div class="muted" style="font-size:12px; margin-bottom:4px;">Expenses</div>
                            <div style="font-size:24px; font-weight:700; color:#ef4444;">${formatCurrency(summary.expenses)}</div>
                        </div>
                        <div>
                            <div class="muted" style="font-size:12px; margin-bottom:4px;">Net</div>
                            <div style="font-size:24px; font-weight:700; color:#${summary.net >= 0 ? '10b981' : 'ef4444'};">${formatCurrency(summary.net)}</div>
                        </div>
                        <div>
                            <div class="muted" style="font-size:12px; margin-bottom:4px;">Transactions</div>
                            <div style="font-size:24px; font-weight:700;">${summary.count}</div>
                        </div>
                    </div>`;
            }
        }

        // Category Chart
        const categories = byCat.map(x => x.category);
        const debits = byCat.map(x => x.debit);
        const credits = byCat.map(x => x.credit);
        const chartDiv = document.getElementById('categoryChart');
        if (categories.length > 0 && chartDiv) {
            Plotly.newPlot('categoryChart', [
                { 
                    x: categories, 
                    y: debits, 
                    name: 'Expenses', 
                    type: 'bar', 
                    marker: { color: '#ef4444' } 
                },
                { 
                    x: categories, 
                    y: credits, 
                    name: 'Income', 
                    type: 'bar', 
                    marker: { color: '#10b981' } 
                },
            ], { 
                barmode: 'group', 
                margin: { t: 20, b: 60, l: 60, r: 20 },
                xaxis: { tickangle: -45 },
                yaxis: { title: 'Amount (₹)' }
            }, { displayModeBar: false });
        } else if (chartDiv) {
            chartDiv.innerHTML = '<p class="muted" style="text-align:center; padding-top:150px;">No data available</p>';
        }

        // Trends Chart
        const trendsDiv = document.getElementById('trendsChart');
        if (trends.length > 0 && trendsDiv) {
            Plotly.newPlot('trendsChart', [
                { 
                    x: trends.map(x => x.month), 
                    y: trends.map(x => x.expenses), 
                    name: 'Expenses', 
                    type: 'scatter', 
                    mode: 'lines+markers', 
                    line: { color: '#ef4444', width: 3 },
                    marker: { size: 8 }
                },
                { 
                    x: trends.map(x => x.month), 
                    y: trends.map(x => x.income), 
                    name: 'Income', 
                    type: 'scatter', 
                    mode: 'lines+markers', 
                    line: { color: '#10b981', width: 3 },
                    marker: { size: 8 }
                },
            ], { 
                margin: { t: 20, b: 60, l: 60, r: 20 },
                xaxis: { title: 'Month', type: 'category', tickangle: -45 },
                yaxis: { title: 'Amount (₹)', zeroline: true, gridcolor: '#f1f5f9' }
            }, { displayModeBar: false });
        } else if (trendsDiv) {
            trendsDiv.innerHTML = '<p class="muted" style="text-align:center; padding-top:150px;">No data available</p>';
        }

        // Recurring
        const r = document.getElementById('recurring');
        if (r) {
            if (recurring.length > 0) {
                r.innerHTML = `
                    <div style="overflow-x:auto;">
                        <table>
                            <thead>
                                <tr>
                                    <th>Description</th>
                                    <th>Occurrences</th>
                                    <th>Average</th>
                                    <th style="text-align:right;">Total</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${recurring.slice(0, 10).map(x => `
                                    <tr>
                                        <td>${x.description || 'N/A'}</td>
                                        <td>${x.occurrences}</td>
                                        <td>${formatCurrency(x.avg)}</td>
                                        <td style="text-align:right;">${formatCurrency(x.total)}</td>
                                    </tr>
                                `).join('')}
                            </tbody>
                        </table>
                    </div>`;
            } else {
                r.innerHTML = '<p class="muted">No recurring payments found.</p>';
            }
        }

        // Transactions
        const tbody = document.getElementById('txTableBody');
        if (tbody) {
            if (txns.length > 0) {
                tbody.innerHTML = txns.map(t => `
                    <tr>
                        <td>${t.date}</td>
                        <td>${t.description}</td>
                        <td><span style="padding:4px 8px; border-radius:4px; font-size:12px; background:${t.type === 'credit' ? '#d1fae5' : '#fee2e2'}; color:${t.type === 'credit' ? '#065f46' : '#dc2626'};">${t.type}</span></td>
                        <td>${t.category}</td>
                        <td style="font-weight:600; text-align:right;">${formatCurrency(t.amount)}</td>
                    </tr>`).join('');
            } else {
                tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;" class="muted">No transactions found. Upload a statement to get started.</td></tr>';
            }
        }
    } catch (err) {
        console.error('Dashboard load error:', err);
        alert(`Failed to load dashboard: ${err.message}`);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    loadDashboard();
});

