"use strict";

const reportForm = el("report-filter");
const percent = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });
const reportDate = new Intl.DateTimeFormat("vi-VN", {
    dateStyle: "short", timeStyle: "medium", timeZone: "Asia/Ho_Chi_Minh",
});

function reportRow(label, values, header = false) {
    const row = document.createElement("tr");
    const cells = [label, values.available_seats, values.sold_seats,
        vnd.format(values.revenue_vnd), percent.format(values.occupancy_percent) + "%"];
    cells.forEach((value, index) => {
        const cell = document.createElement(header || index === 0 ? "th" : "td");
        if (index === 0) cell.scope = "row";
        cell.textContent = value;
        row.append(cell);
    });
    return row;
}

async function loadReport() {
    const button = reportForm.querySelector("button");
    const params = new URLSearchParams();
    for (const [key, value] of new FormData(reportForm)) {
        if (value) params.set(key, value);
    }
    button.disabled = true;
    el("report-content").hidden = true;
    message("report-status", "Đang tổng hợp…");
    try {
        const data = await api("/api/reports?" + params);
        const scope = ["Chốt " + reportDate.format(data.as_of)];
        if (data.filters.film_id) scope.push("Phim #" + data.filters.film_id);
        if (data.filters.show_id) scope.push("Suất #" + data.filters.show_id);
        if (data.filters.date_from) scope.push("Từ " + data.filters.date_from);
        if (data.filters.date_to) scope.push("Đến " + data.filters.date_to);
        el("report-scope").textContent = scope.join(" · ");
        el("report-rows").replaceChildren(...data.rows.map((row) => reportRow(row.label, row)));
        el("report-total").replaceChildren(reportRow("Tổng", data.totals, true));
        el("report-content").hidden = false;
        message("report-status", data.rows.length ? "" : "Không có suất trong phạm vi đã chọn.");
    } catch (error) {
        message("report-status", error instanceof ApiError ? error.message : "Không tải được báo cáo. Hãy thử lại.", "error");
    } finally {
        button.disabled = false;
    }
}
reportForm.addEventListener("submit", (event) => {
    event.preventDefault();
    loadReport();
});
loadReport();
