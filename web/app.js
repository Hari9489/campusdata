"use strict";

// Shared message area: success, waiting and errors.
const message = document.querySelector("#message");
let currentDataset = null;
let followId = 0; // number of the current follow-up: a new follow-up (or a deletion) stops the old one

// Call the API and return the JSON, or throw an Error with a readable message.
async function request(path, options = {}) {
    let response;
    try {
        response = await fetch(path, options);
    } catch {
        throw new Error("Server unreachable: check that the API is running.");
    }
    if (response.status === 204) return null; // deletion: no body
    const text = await response.text();
    let body = null;
    try {
        body = text ? JSON.parse(text) : null;
    } catch {
        body = null; // non-JSON response (e.g. Nginx error page)
    }
    if (!response.ok) {
        let detail = body && body.detail;
        if (Array.isArray(detail)) detail = detail.map((d) => d.msg).join(" ; "); // 422 errors
        throw new Error(`Error ${response.status}: ${detail || response.statusText}`);
    }
    return body;
}

// Create a <td> cell with text (never HTML).
function cell(text) {
    const td = document.createElement("td");
    td.textContent = text ?? "-";
    return td;
}

function statusCell(status) {
    const td = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = "badge";
    if (status === "succeeded") badge.classList.add("badge-succeeded");
    else if (status === "pending") badge.classList.add("badge-pending");
    else if (status === "failed") badge.classList.add("badge-failed");
    badge.textContent = status ?? "-";
    td.append(badge);
    return td;
}

// Show the list of datasets. textContent: a name containing <b> stays text.
function renderDatasets(datasets) {
    const list = document.querySelector("#datasets");
    list.replaceChildren();
    if (datasets.length === 0) {
        const empty = document.createElement("li");
        empty.textContent = "No dataset yet.";
        list.append(empty);
        return;
    }
    for (const dataset of datasets) {
        const item = document.createElement("li");
        item.className = "dataset-item";

        const open = document.createElement("button");
        open.type = "button";
        open.className = "dataset-open-btn";
        open.textContent = `${dataset.name} (${dataset.measurement_count} measurements)`;
        open.addEventListener("click", () => openDataset(dataset));

        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "btn btn-danger-ghost";
        remove.textContent = "Delete";
        remove.addEventListener("click", () => deleteDataset(dataset));

        item.append(open, remove);
        list.append(item);
    }
}

async function loadDatasets() {
    const list = document.querySelector("#datasets");
    list.textContent = "Loading…"; // "loading" state, visible in the list
    try {
        renderDatasets(await request("/api/datasets"));
    } catch (error) {
        list.textContent = ""; // "error" state: do not show a fake empty list
        message.textContent = error.message;
    }
}

// Delete a dataset after confirmation. Cancelling sends no request.
async function deleteDataset(dataset) {
    const ok = confirm(
        `Delete "${dataset.name}" and its ${dataset.measurement_count} measurements?`,
    );
    if (!ok) return;
    try {
        await request(`/api/datasets/${dataset.id}`, { method: "DELETE" }); // 204: no body
        message.textContent = `Dataset "${dataset.name}" deleted.`;
        if (currentDataset && currentDataset.id === dataset.id) {
            followId++; // stop following an upload of this dataset
            currentDataset = null;
            document.querySelector("#dataset-detail").hidden = true;
        }
        await loadDatasets();
    } catch (error) {
        message.textContent = error.message;
    }
}

function openDataset(dataset) {
    currentDataset = dataset;
    document.querySelector("#dataset-detail").hidden = false;
    document.querySelector("#detail-title").textContent = dataset.name;
    document.querySelector("#report").replaceChildren();
    loadIngestions();
    loadStats();
}

// Show the uploads of the open dataset, with a "Report" and a "Retry" button.
async function loadIngestions() {
    if (!currentDataset) return; // no open dataset (e.g. it was just deleted)
    const body = document.querySelector("#ingestions");
    body.replaceChildren();
    let ingestions;
    try {
        ingestions = await request(`/api/datasets/${currentDataset.id}/ingestions`);
    } catch (error) {
        message.textContent = error.message;
        return;
    }
    if (ingestions.length === 0) {
        const row = document.createElement("tr");
        const td = cell("No upload for this dataset.");
        td.colSpan = 6;
        row.append(td);
        body.append(row);
        return;
    }
    for (const ingestion of ingestions) {
        const row = document.createElement("tr");
        row.append(
            cell(ingestion.filename),
            statusCell(ingestion.status), // the status is written in full, not only shown as a colour
            cell(ingestion.rows_accepted),
            cell(ingestion.rows_rejected),
            cell(ingestion.rows_duplicate),
        );
        const actions = document.createElement("td");
        const report = document.createElement("button");
        report.type = "button";
        report.className = "btn btn-secondary btn-sm";
        report.textContent = "Report";
        report.addEventListener("click", () => showReport(ingestion));
        actions.append(report);
        if (ingestion.status === "failed") {
            const retry = document.createElement("button");
            retry.type = "button";
            retry.className = "btn btn-secondary btn-sm";
            retry.textContent = "Retry";
            retry.addEventListener("click", () => retryIngestion(ingestion, retry));
            actions.append(" ", retry);
        }
        row.append(actions);
        body.append(row);
    }
}

// Report of an upload: counters, failure message and rejected lines (20 at most).
function showReport(ingestion) {
    const zone = document.querySelector("#report");
    zone.replaceChildren();
    const title = document.createElement("h4");
    title.textContent = `Report: ${ingestion.filename} (${ingestion.status})`;
    zone.append(title);
    if (ingestion.error_message) {
        const p = document.createElement("p");
        p.textContent = `File refused: ${ingestion.error_message}`;
        zone.append(p);
    }
    if (ingestion.errors.length === 0) {
        const p = document.createElement("p");
        p.textContent = "No rejected line.";
        zone.append(p);
        return;
    }
    const list = document.createElement("ul");
    for (const error of ingestion.errors) {
        const item = document.createElement("li");
        item.textContent = `Line ${error.line}: ${error.reason}`;
        list.append(item);
    }
    zone.append(list);
    if (ingestion.rows_rejected > ingestion.errors.length) {
        const more = document.createElement("p");
        more.textContent = `… and ${ingestion.rows_rejected - ingestion.errors.length} other rejected lines.`;
        zone.append(more);
    }
}

// Retry a failed upload: it goes back to pending, then its processing is followed.
async function retryIngestion(ingestion, button) {
    button.disabled = true;
    try {
        await request(`/api/ingestions/${ingestion.id}/retry`, { method: "POST" });
        message.textContent = `Upload "${ingestion.filename}" retried.`;
        await loadIngestions();
        await followIngestion(ingestion.id);
        await loadIngestions();
    } catch (error) {
        message.textContent = error.message; // e.g. 409 if the upload is no longer failed
        button.disabled = false;
    }
}

// Convert the value of a datetime-local field (local time) into an ISO date with time zone.
function toIso(value) {
    return value ? new Date(value).toISOString() : null;
}

// Indicator table, with the room and period filters.
async function loadStats() {
    if (!currentDataset) return;
    const body = document.querySelector("#stats");
    body.replaceChildren();
    const params = new URLSearchParams();
    const room = document.querySelector("#room").value.trim();
    const from = toIso(document.querySelector("#from").value);
    const to = toIso(document.querySelector("#to").value);
    if (room) params.set("room", room);
    if (from) params.set("from", from);
    if (to) params.set("to", to);
    let stats;
    try {
        stats = await request(`/api/datasets/${currentDataset.id}/stats?${params}`);
    } catch (error) {
        message.textContent = error.message; // e.g. 422 if the period is reversed
        return;
    }
    if (stats.rooms.length === 0) {
        const row = document.createElement("tr");
        const td = cell("No measurement matches this filter.");
        td.colSpan = 8;
        row.append(td);
        body.append(row);
        return;
    }
    for (const r of stats.rooms) {
        const row = document.createElement("tr");
        row.append(
            cell(r.room),
            cell(r.measurements),
            cell(r.co2_avg),
            cell(r.co2_min),
            cell(r.co2_max),
            cell(r.temperature_avg),
            cell(r.humidity_avg),
            cell(new Date(r.last_measured_at).toLocaleString("en-GB")),
        );
        body.append(row);
    }
}

document.querySelector("#stats-form").addEventListener("submit", (event) => {
    event.preventDefault();
    loadStats();
});

document.querySelector("#dataset-form").addEventListener("submit", async (event) => {
    event.preventDefault(); // do not reload the page
    const button = event.submitter;
    button.disabled = true; // avoid a double click
    try {
        const dataset = await request("/api/datasets", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                name: document.querySelector("#name").value,
                owner: document.querySelector("#owner").value,
            }),
        });
        message.textContent = `Dataset "${dataset.name}" created.`;
        event.target.reset();
        await loadDatasets();
    } catch (error) {
        message.textContent = error.message;
    } finally {
        button.disabled = false; // always enable again, even after an error
    }
});

// Query the upload every 2 s, at most 60 times, until succeeded or failed.
async function followIngestion(id) {
    const mine = ++followId;
    const status = document.querySelector("#ingestion-status");
    for (let attempt = 0; attempt < 60; attempt++) {
        if (mine !== followId) return null; // another follow-up took over
        const ingestion = await request(`/api/ingestions/${id}`);
        status.textContent = `Status: ${ingestion.status}`;
        if (ingestion.status === "succeeded") {
            status.textContent += ` - ${ingestion.rows_accepted} accepted, ${ingestion.rows_rejected} rejected, ${ingestion.rows_duplicate} duplicates`;
            return ingestion;
        }
        if (ingestion.status === "failed") {
            status.textContent += ` - ${ingestion.error_message}`;
            return ingestion;
        }
        await new Promise((resolve) => setTimeout(resolve, 2000));
    }
    status.textContent += " - not processed yet (is the worker running?)";
}

document.querySelector("#upload").addEventListener("click", async (event) => {
    const file = document.querySelector("#file").files[0];
    if (!file || !currentDataset) {
        message.textContent = "First choose a dataset and a file.";
        return;
    }
    event.target.disabled = true;
    document.querySelector("#ingestion-status").textContent = "Sending the file…";
    try {
        const url = `/api/datasets/${currentDataset.id}/ingestions?filename=${encodeURIComponent(file.name)}`;
        // Set the type: otherwise some systems send an empty type (refused with 415).
        const ingestion = await request(url, {
            method: "POST",
            headers: { "Content-Type": "text/csv" },
            body: file,
        });
        message.textContent = "File received (202): processing pending.";
        await loadIngestions(); // the new upload appears right away as pending
        await followIngestion(ingestion.id);
        await loadIngestions();
        await loadStats();
        await loadDatasets();
    } catch (error) {
        message.textContent = error.message;
    } finally {
        event.target.disabled = false;
    }
});

async function loadVersion() {
    try {
        document.querySelector("#version").textContent = (await request("/api/version")).version;
    } catch {
        document.querySelector("#version").textContent = "unknown";
    }
}

loadDatasets();
loadVersion();