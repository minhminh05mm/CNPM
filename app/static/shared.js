"use strict";

const el = (id) => document.getElementById(id);
const vietnamTime = new Intl.DateTimeFormat("vi-VN", {
    dateStyle: "short", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh",
});
const vnd = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" });
const labels = {
    AVAILABLE: "Trống", HELD: "Đang giữ", SOLD: "Đã bán",
    DRAFT: "Nháp", PUBLISHED: "Đã công bố", CANCELLED: "Đã hủy",
    APPROVED: "Đã phát vé", PAID: "Đã phát vé", DECLINED: "Thanh toán bị từ chối",
    REFUND_REQUIRED: "Cần hoàn tiền mô phỏng", REJECTED_EXPIRED: "Đơn quầy đã hết hạn",
    EXPIRED: "Hết hạn giữ", VOID: "Đơn đã hủy", VALID: "Hợp lệ",
    NEEDS_REFUND_OR_EXCHANGE: "Cần hoàn hoặc đổi", REFUNDED: "Đã hoàn", EXCHANGED: "Đã đổi",
};

class ApiError extends Error {
    constructor(status, data) {
        super(data.message || "Yêu cầu chưa thực hiện được.");
        this.status = status;
        this.code = data.error;
    }
}

async function api(path, method = "GET", body) {
    const options = { method, cache: "no-store" };
    if (body !== undefined) {
        options.headers = { "Content-Type": "application/json" };
        options.body = JSON.stringify(body);
    }
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new ApiError(response.status, data);
    return data;
}

function message(id, value, kind = "") {
    el(id).textContent = value;
    el(id).dataset.kind = kind;
}

function action(text, handler, style = "secondary") {
    const button = document.createElement("button");
    button.type = "button";
    button.className = style;
    button.textContent = text;
    button.addEventListener("click", handler);
    return button;
}

function listRow(title, detail) {
    const line = document.createElement("li");
    const text = document.createElement("div");
    const name = document.createElement("strong");
    const desc = document.createElement("div");
    name.textContent = title;
    desc.className = "row-detail";
    desc.textContent = detail;
    text.append(name, desc);
    line.append(text);
    return line;
}
