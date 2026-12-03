"use strict";

const catalogStatus = "catalog-status";
const seatForm = el("seats-form");
const empty = { films: [], rooms: [], seats: [], accounts: [] };
let catalog = empty;

const specs = {
    films: {
        title: "Phim mới",
        name: (item) => item.title,
        detail: (item) => item.duration_min + " phút · " + (item.is_listed ? "Đang niêm yết" : "Đã ngừng niêm yết"),
        defaults: { title: "", duration_min: "", is_listed: true },
    },
    rooms: {
        title: "Phòng mới",
        name: (item) => item.name,
        detail: (item) => item.is_active ? "Đang hoạt động" : "Ngừng hoạt động",
        defaults: { name: "", is_active: true },
    },
    seats: {
        title: "Ghế mới",
        name: (item) => item.label,
        detail: (item) => item.is_enabled ? "Khả dụng" : "Đã tắt",
        defaults: { label: "", is_enabled: true },
    },
    accounts: {
        title: "Tài khoản mới",
        name: (item) => item.username,
        detail: (item) => item.role + " · " + (item.is_active ? "Đang hoạt động" : "Đã khóa"),
        defaults: { username: "", role: "CUSTOMER", password: "", is_active: true },
    },
};

function entries(type) {
    return type === "seats"
        ? catalog.seats.filter((item) => item.room_id === Number(seatForm.elements.room_id.value))
        : catalog[type];
}

function showValues(type, form) {
    const spec = specs[type];
    const selected = entries(type).find((item) => item.id === Number(form.elements.record.value));
    for (const [name, fallback] of Object.entries(spec.defaults)) {
        const field = form.elements[name];
        const value = selected?.[name] ?? fallback;
        if (field.type === "checkbox") field.checked = Boolean(value);
        else field.value = value;
    }
    if (type === "accounts") form.elements.password.required = !selected;
    form.querySelector("button").disabled = type === "seats" && !seatForm.elements.room_id.value;
}

function render(type, choice) {
    const form = el(type + "-form");
    const spec = specs[type];
    const select = form.elements.record;
    const prior = choice ?? select.value;
    const list = el(type + "-list");
    select.replaceChildren(new Option(spec.title, ""));
    list.replaceChildren();
    for (const item of entries(type)) {
        const name = "#" + item.id + " · " + spec.name(item);
        select.add(new Option(name, item.id));
        const row = listRow(name, spec.detail(item));
        row.append(action("Sửa", () => {
            select.value = item.id;
            showValues(type, form);
            select.focus();
        }));
        list.append(row);
    }
    select.value = Array.from(select.options).some((option) => option.value === String(prior)) ? prior : "";
    showValues(type, form);
}

async function load(type, id) {
    catalog = await api("/api/catalog");
    const rooms = seatForm.elements.room_id;
    const prior = rooms.value;
    rooms.replaceChildren(...catalog.rooms.map((room) => new Option(room.name, room.id)));
    if (catalog.rooms.some((room) => String(room.id) === prior)) rooms.value = prior;
    for (const name of Object.keys(specs)) render(name, name === type ? id : null);
}

for (const type of Object.keys(specs)) {
    const form = el(type + "-form");
    form.elements.record.addEventListener("change", () => showValues(type, form));
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const fields = form.elements;
        const id = fields.record.value;
        const endpoint = type === "seats" ? "rooms/" + fields.room_id.value + "/seats" : type;
        const button = form.querySelector("button");
        const payload = {};
        for (const key of Object.keys(specs[type].defaults)) {
            const field = fields[key];
            payload[key] = field.type === "checkbox" ? field.checked
                : field.type === "number" ? field.valueAsNumber : field.value;
        }
        button.disabled = true;
        try {
            const result = await api("/api/catalog/" + endpoint + (id ? "/" + id : ""), id ? "PUT" : "POST", payload);
            await load(type, result.id);
            message(catalogStatus, "Đã lưu bản ghi #" + result.id + ".", "success");
        } catch (error) {
            message(catalogStatus, error instanceof ApiError ? error.message : "Không tải được dữ liệu. Hãy mở lại trang để kiểm tra.", "error");
        } finally {
            button.disabled = type === "seats" && !seatForm.elements.room_id.value;
        }
    });
}
seatForm.elements.room_id.addEventListener("change", () => render("seats", ""));
load().catch(() => message(catalogStatus, "Không tải được danh mục.", "error"));
