"use strict";

const searchForm = el("ticket-search");
const changeForm = el("change-form");
const historyForm = el("change-history");
const fields = changeForm.elements;
const submit = changeForm.querySelector("button");
let selectedTicket;
let pending;
let busy = false;
let showRevision = 0;
let seatRevision = 0;

function describeTicket(ticket) {
    return [ticket.film_title, vietnamTime.format(ticket.start_at), ticket.room_name,
        "Ghế " + ticket.seat_label, vnd.format(ticket.price_vnd), labels[ticket.status]].join(" · ");
}

async function searchTickets() {
    const list = el("change-tickets");
    list.replaceChildren();
    const query = new URLSearchParams({ code: searchForm.elements.code.value.trim() });
    try {
        const { tickets } = await api("/api/ticket-actions/tickets?" + query);
        for (const ticket of tickets) {
            const row = listRow(ticket.code, describeTicket(ticket));
            if (ticket.status === "VALID" && ticket.channel === "ONLINE"
                && !ticket.printed_at && !ticket.checked_in_at) {
                row.append(action("Chọn vé", () => {
                    if (busy || pending) return;
                    selectedTicket = ticket;
                    fields.ticket_code.value = ticket.code;
                    fields.reason.value = "";
                    message("action-status", "");
                    changeKind();
                }));
            }
            list.append(row);
        }
        message("ticket-status", tickets.length ? "" : "Chưa có vé phù hợp.");
    } catch (error) {
        message("ticket-status", error instanceof ApiError ? error.message : "Không tải được vé.", "error");
    }
}

function updateButton() {
    const exchangeReady = fields.kind.value !== "EXCHANGE" ||
        fields.target_show_id.value && fields.target_seat_id.value;
    submit.disabled = busy || !pending && (!selectedTicket || !exchangeReady);
    submit.textContent = pending && !busy ? "Thử lại yêu cầu" : "Xác nhận xử lý";
    for (const name of ["kind", "target_show_id", "target_seat_id", "reason"]) {
        fields[name].disabled = Boolean(busy || pending);
    }
}

async function changeKind() {
    const revision = ++showRevision;
    seatRevision++;
    const exchange = fields.kind.value === "EXCHANGE";
    el("exchange-target").hidden = !exchange;
    fields.target_show_id.replaceChildren(new Option("Chọn suất", ""));
    fields.target_seat_id.replaceChildren(new Option("Chọn ghế", ""));
    updateButton();
    if (!exchange || !selectedTicket) return;
    try {
        const { showtimes } = await api("/api/lookup/showtimes?film_id=" + selectedTicket.film_id);
        if (revision !== showRevision) return;
        for (const show of showtimes) {
            if (show.show_id !== selectedTicket.show_id && show.start_at > Date.now()) {
                const name = "#" + show.show_id + " · " + vietnamTime.format(show.start_at)
                    + " · " + show.room_name + " · " + vnd.format(show.price_vnd);
                fields.target_show_id.add(new Option(name, show.show_id));
            }
        }
        message("action-status", fields.target_show_id.options.length > 1 ? "" : "Chưa có suất đích cùng phim.");
    } catch {
        if (revision === showRevision) message("action-status", "Không tải được danh sách suất đích.", "error");
    }
}

async function loadTargetSeats() {
    const revision = ++seatRevision;
    const showId = fields.target_show_id.value;
    fields.target_seat_id.replaceChildren(new Option("Chọn ghế", ""));
    updateButton();
    if (!showId) return;
    try {
        const { seats } = await api("/api/shows/" + showId + "/seats");
        if (revision !== seatRevision) return;
        for (const seat of seats) {
            if (seat.state === "AVAILABLE") fields.target_seat_id.add(new Option(seat.seat_label, seat.seat_id));
        }
        message("action-status", fields.target_seat_id.options.length > 1 ? "" : "Suất đích không còn ghế trống.");
    } catch {
        if (revision === seatRevision) message("action-status", "Không tải được sơ đồ ghế đích.", "error");
    }
}

async function loadHistory() {
    if (!historyForm) return;
    const history = el("action-history");
    const query = new URLSearchParams({ code: historyForm.elements.code.value.trim() });
    try {
        const { actions } = await api("/api/ticket-actions/history?" + query);
        history.replaceChildren(...actions.map((item) => {
            const label = item.kind === "REFUND" ? "Hoàn vé" : "Đổi vé";
            const outcome = item.outcome === "COMPLETED" ? "Hoàn tất" : "Từ chối (" + item.result_code + ")";
            const detail = [vietnamTime.format(item.happened_at), item.username, outcome, item.reason,
                item.replacement_code, item.refund_receipt,
                item.refund_vnd !== null && vnd.format(item.refund_vnd)].filter(Boolean).join(" · ");
            return listRow(label + " · " + item.ticket_code, detail);
        }));
        message("history-status", actions.length ? "" : "Chưa có thao tác trong phạm vi đã chọn.");
    } catch {
        message("history-status", "Không tải được lịch sử.", "error");
    }
}

searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    searchTickets();
});
historyForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    loadHistory();
});
fields.kind.addEventListener("change", changeKind);
fields.target_show_id.addEventListener("change", loadTargetSeats);
fields.target_seat_id.addEventListener("change", updateButton);
changeForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !selectedTicket) return;
    if (!pending) {
        pending = {
            ticket_code: selectedTicket.code, kind: fields.kind.value, reason: fields.reason.value.trim(),
            request_code: crypto.randomUUID(),
        };
        if (pending.kind === "EXCHANGE") {
            pending.target_show_id = Number(fields.target_show_id.value);
            pending.target_seat_id = Number(fields.target_seat_id.value);
        }
    }
    busy = true;
    updateButton();
    try {
        const result = await api("/api/ticket-actions", "POST", pending);
        pending = null;
        selectedTicket = null;
        changeForm.reset();
        el("exchange-target").hidden = true;
        message("action-status", result.kind === "REFUND"
            ? "Đã hoàn " + vnd.format(result.refund_vnd) + " · Phiếu " + result.refund_receipt
            : "Đã đổi sang vé " + result.replacement_code + " · Giá mới " + vnd.format(result.new_price_vnd),
            "success");
        searchTickets();
        loadHistory();
    } catch (error) {
        if (error instanceof ApiError && error.status < 500) {
            pending = null;
            if (error.code === "SEAT_UNAVAILABLE") await loadTargetSeats();
            message("action-status", error.message, "error");
            loadHistory();
        } else {
            message("action-status", "Chưa nhận được kết quả. Dùng Thử lại yêu cầu để tra lại cùng thao tác.", "pending");
        }
    } finally {
        busy = false;
        updateButton();
    }
});
updateButton();
if (el("ticket-changes").dataset.role === "CUSTOMER") searchTickets();
loadHistory();
