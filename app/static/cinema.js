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

const search = el("search");
let searchRevision = 0;
async function loadShows(filters = new URLSearchParams()) {
    const revision = ++searchRevision;
    message("search-status", "Đang tải lịch…");
    el("shows").replaceChildren();
    try {
        const { showtimes } = await api("/api/lookup/showtimes?" + filters);
        if (revision !== searchRevision) return;
        for (const show of showtimes) {
            const detail = show.room_name + " · " + vietnamTime.format(show.start_at)
                + " · " + vnd.format(show.price_vnd) + " · Suất #" + show.show_id;
            const row = listRow(show.film_title, detail);
            if (el("booking")) row.append(action("Chọn suất", () => selectShow(show)));
            el("shows").append(row);
        }
        message("search-status", showtimes.length ? "" : "Không tìm thấy suất chiếu phù hợp.");
    } catch {
        if (revision === searchRevision) {
            message("search-status", "Không tải được lịch chiếu. Hãy thử lại.", "error");
        }
    }
}

search.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(search);
    const filters = new URLSearchParams();
    for (const key of ["film_id", "show_id"]) {
        if (values.get(key)) filters.set(key, values.get(key));
    }
    if (values.get("date")) {
        const first = Date.parse(values.get("date") + "T00:00:00+07:00");
        filters.set("date_from", first);
        filters.set("date_to", first + 86_400_000 - 1);
    }
    if (!filters.size) {
        searchRevision++;
        el("shows").replaceChildren();
        message("search-status", "Chọn phim, ngày chiếu hoặc nhập mã suất để tìm.", "error");
        return;
    }
    loadShows(filters);
});
el("show-all").addEventListener("click", () => {
    search.reset();
    loadShows();
});

let show;
let order;
let attempt;
let busy = false;
let timer;
let seatRevision = 0;
let seatSignature = "";
let seatReadFailed = false;
const selected = new Set();
const seatLabels = new Map();

function updateSelection() {
    const names = Array.from(selected, (id) => seatLabels.get(id));
    el("selected-count").textContent = names.length ? "Ghế đã chọn: " + names.join(", ") : "0 ghế đã chọn";
    el("hold").disabled = !selected.size || busy || Boolean(order);
}

function updateOrderButtons() {
    const ended = ["PAID", "APPROVED", "REFUND_REQUIRED", "REJECTED_EXPIRED", "VOID"]
        .includes(order?.status);
    el("approve").disabled = busy || ended;
    el("decline").disabled = busy || ended;
    el("check-order").disabled = busy;
    el("new-order").disabled = busy;
    updateSelection();
}

async function readSeats(showId) {
    const revision = ++seatRevision;
    try {
        const { seats } = await api("/api/shows/" + showId + "/seats");
        if (revision !== seatRevision || show?.show_id !== showId) return;
        if (seatReadFailed) message("seat-status", "");
        seatReadFailed = false;
        const signature = JSON.stringify(seats);
        if (seatSignature === signature) return;
        seatSignature = signature;
        const open = new Set(seats.filter((seat) => seat.state === "AVAILABLE").map((seat) => seat.seat_id));
        for (const id of selected) {
            if (!open.has(id)) selected.delete(id);
        }
        el("seats").replaceChildren();
        seatLabels.clear();
        for (const seat of seats) {
            seatLabels.set(seat.seat_id, seat.seat_label);
            const button = action(seat.seat_label, () => {
                if (order || busy) return;
                if (selected.has(seat.seat_id)) selected.delete(seat.seat_id);
                else if (selected.size < 8) selected.add(seat.seat_id);
                else {
                    message("seat-status", "Mỗi đơn giữ tối đa 8 ghế.", "error");
                    return;
                }
                button.setAttribute("aria-pressed", selected.has(seat.seat_id));
                updateSelection();
            }, "seat");
            const state = document.createElement("span");
            state.textContent = labels[seat.state];
            button.append(state);
            button.disabled = seat.state !== "AVAILABLE";
            button.setAttribute("aria-pressed", selected.has(seat.seat_id));
            el("seats").append(button);
        }
        updateSelection();
    } catch {
        if (show?.show_id === showId && revision === seatRevision) {
            seatReadFailed = true;
            message("seat-status", "Không tải được sơ đồ ghế. Hệ thống sẽ thử lại.", "error");
        }
    }
}

async function pollSeats(showId) {
    await readSeats(showId);
    if (show?.show_id === showId) timer = setTimeout(() => pollSeats(showId), 750);
}

function selectShow(choice) {
    if (busy || (order && show?.show_id !== choice.show_id)) {
        message("seat-status", "Kết thúc thao tác trên đơn hiện tại trước khi đổi suất.", "pending");
        return;
    }
    if (show?.show_id === choice.show_id) return;
    clearTimeout(timer);
    show = choice;
    selected.clear();
    seatSignature = "";
    el("seats").replaceChildren();
    el("seat-actions").hidden = false;
    el("selected-show").textContent = choice.film_title + " · " + vietnamTime.format(choice.start_at);
    message("seat-status", "");
    updateSelection();
    pollSeats(choice.show_id);
}

function deadline() {
    if (!order || !["HELD", "DECLINED"].includes(order.status)) {
        el("order-deadline").textContent = "";
        return;
    }
    const remaining = Math.max(0, Math.ceil((order.expires_at - Date.now()) / 1000));
    el("order-deadline").textContent = remaining
        ? "Hạn giữ còn " + remaining + " giây"
        : "Hạn giữ đã hết. Hãy tra trạng thái hoặc đặt đơn mới.";
}

function showOrder(data) {
    order = { ...order, ...data };
    el("order").hidden = false;
    el("order-code").textContent = "Mã đơn " + order.order_code;
    message("order-state", labels[data.outcome || order.status] || order.status);
    const list = el("issued-tickets");
    list.replaceChildren();
    for (const ticket of data.tickets || []) {
        const code = typeof ticket === "string" ? ticket : ticket.code;
        list.append(listRow(code, typeof ticket === "string" ? "" : (labels[ticket.status] || "")));
    }
    deadline();
    updateOrderButtons();
}

async function holdSeats() {
    if (busy || order || !selected.size) return;
    const seatIds = [...selected];
    const names = seatIds.map((id) => seatLabels.get(id));
    busy = true;
    updateSelection();
    message("seat-status", "");
    try {
        const data = await api("/api/orders/hold", "POST", {
            show_id: show.show_id, seat_ids: seatIds, channel: el("booking").dataset.channel,
        });
        el("order-seats").textContent = "Ghế trong đơn: " + names.join(", ");
        selected.clear();
        showOrder(data);
        message("seat-status", "Đã giữ toàn bộ ghế của đơn.", "success");
    } catch (error) {
        message("seat-status", error.message, "error");
    } finally {
        // Reload after every attempt, including when another buyer just took a seat.
        await readSeats(show.show_id);
        busy = false;
        updateOrderButtons();
    }
}

async function pay(result) {
    if (busy || !order) return;
    busy = true;
    updateOrderButtons();
    attempt ||= { transaction_code: crypto.randomUUID(), payment_result: result };
    el("transaction-code").textContent = "Mã giao dịch " + attempt.transaction_code;
    try {
        showOrder(await api("/api/orders/" + order.order_code + "/pay", "POST", attempt));
        attempt = null;
    } catch (error) {
        const detail = error instanceof ApiError ? error.message + " " : "";
        message("order-state", detail + "Cần kiểm tra. Dùng Tra trạng thái đơn để đối chiếu.", "pending");
    } finally {
        await readSeats(show.show_id);
        busy = false;
        updateOrderButtons();
    }
}

async function checkOrder() {
    if (!order || busy) return;
    busy = true;
    updateOrderButtons();
    try {
        showOrder(await api("/api/orders/" + order.order_code));
    } catch {
        message("order-state", "Chưa tải được trạng thái. Hãy thử tra lại.", "pending");
    } finally {
        busy = false;
        updateOrderButtons();
    }
}

if (el("booking")) {
    el("hold").addEventListener("click", holdSeats);
    el("approve").addEventListener("click", () => pay("SUCCESS"));
    el("decline").addEventListener("click", () => pay("FAILED"));
    el("check-order").addEventListener("click", checkOrder);
    el("new-order").addEventListener("click", () => {
        order = null;
        attempt = null;
        el("order").hidden = true;
        el("transaction-code").textContent = "";
        el("seat-status").textContent = "";
        updateSelection();
    });
    setInterval(deadline, 1000);
}

if (el("lookup")) {
    el("lookup").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const params = new URLSearchParams([[form.get("lookup_by"), form.get("lookup_code").trim()]]);
        el("lookup-results").replaceChildren();
        message("lookup-status", "Đang tra vé…");
        try {
            const { tickets } = await api("/api/lookup/tickets?" + params);
            for (const ticket of tickets) {
                const row = listRow(ticket.ticket_code, labels[ticket.status] + " · " + ticket.seat_label);
                if (ticket.status === "VALID") {
                    let requestCode;
                    row.append(action("In lại", async (click) => {
                        const button = click.currentTarget;
                        button.disabled = true;
                        requestCode ||= crypto.randomUUID();
                        try {
                            const result = await api("/api/lookup/tickets/reprint", "POST", {
                                ticket_code: ticket.ticket_code, request_code: requestCode,
                                printer_success: !el("printer-failure").checked,
                            });
                            requestCode = null;
                            message("lookup-status", "Đã in lại " + result.ticket_code
                                + " · Số lần in lại: " + result.reprint_count, "success");
                        } catch (error) {
                            if (error instanceof ApiError) requestCode = null;
                            message("lookup-status", error.message, "error");
                        } finally {
                            button.disabled = false;
                        }
                    }));
                }
                el("lookup-results").append(row);
            }
            message("lookup-status", tickets.length ? "" : "Không tìm thấy vé phù hợp.");
        } catch (error) {
            message("lookup-status", error.message, "error");
        }
    });
}

if (el("manage")) {
    const records = new Map(JSON.parse(el("managed-data").textContent).map((row) => [row.show_id, row]));
    const which = el("managed-show");
    const edit = el("edit-show");
    const selectedRecord = () => records.get(Number(which.value));

    function displayRecord() {
        const data = selectedRecord();
        el("cancel-button").disabled = data?.state !== "PUBLISHED";
        if (!edit) return;
        const enabled = data?.state !== "CANCELLED";
        el("save-show").disabled = !enabled;
        el("save-show").textContent = data ? "Lưu thay đổi" : "Tạo suất";
        el("publish-show").disabled = data?.state !== "DRAFT";
        if (data) {
            for (const key of ["film_id", "room_id", "price_vnd"]) edit.elements[key].value = data[key];
            edit.elements.start_at.value = new Date(data.start_at + 7 * 3_600_000).toISOString().slice(0, 16);
        } else {
            edit.reset();
        }
    }

    function displayOptions(id) {
        which.replaceChildren(new Option(edit ? "Suất mới" : "Chọn suất đã công bố", ""));
        for (const data of records.values()) {
            which.add(new Option("#" + data.show_id + " · " + data.film_title + " · "
                + vietnamTime.format(data.start_at) + " · " + labels[data.state], data.show_id));
        }
        which.value = id || "";
        displayRecord();
    }

    let manageBusy = false;
    async function updateSchedule(path, method, payload, data, note) {
        if (manageBusy) return;
        manageBusy = true;
        try {
            const result = await api("/api/showtimes" + path, method, payload);
            records.set(result.show_id, { ...data, ...result });
            displayOptions(result.show_id);
            message("manage-status", note, "success");
            search.reset();
            loadShows();
        } catch (error) {
            message("manage-status", error.message, "error");
        } finally {
            manageBusy = false;
        }
    }

    which.addEventListener("change", displayRecord);
    displayOptions();
    edit?.addEventListener("submit", (event) => {
        event.preventDefault();
        const data = selectedRecord();
        const fields = edit.elements;
        const payload = {
            film_id: Number(fields.film_id.value), room_id: Number(fields.room_id.value),
            start_at: Date.parse(fields.start_at.value + "+07:00"),
            price_vnd: Number(fields.price_vnd.value),
        };
        if (data) payload.revision = data.revision;
        const details = { ...data, ...payload,
            film_title: fields.film_id.selectedOptions[0].text,
            room_name: fields.room_id.selectedOptions[0].text };
        updateSchedule(data ? "/" + data.show_id : "", data ? "PUT" : "POST", payload,
            details, data ? "Đã cập nhật suất." : "Đã tạo suất nháp.");
    });
    el("publish-show")?.addEventListener("click", () => {
        const record = selectedRecord();
        updateSchedule("/" + record.show_id + "/publish", "POST", { revision: record.revision },
            record, "Đã công bố suất.");
    });
    el("cancel-show").addEventListener("submit", (event) => {
        event.preventDefault();
        const record = selectedRecord();
        if (record?.state !== "PUBLISHED") return;
        updateSchedule("/" + record.show_id + "/cancel", "POST", {
            revision: record.revision, reason: event.currentTarget.elements.reason.value,
        }, record, "Đã hủy suất.");
    });
}

loadShows();
