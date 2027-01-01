// Single data source
const METRICS_FILE = 'https://raw.githubusercontent.com/dmitry-lab-git/projects/auto_updates/digital_living_room/system_report_data.json';

// Registry for modal telemetry sections
const MODAL_REGISTRY = {};
let LAST_SYNC_STR = '';

// Apply timestamp to all .timestamp nodes (including async partials)
function applyTimestamps() {
    if (!LAST_SYNC_STR) return;
    document.querySelectorAll('.timestamp').forEach(el => {
        el.innerText = `auto-updated: ${LAST_SYNC_STR}`;
    });
}

// Strict date parser (DD.MM.YYYY HH:MM:SS) from updated_at field
function parseOSDate(raw) {
    if (!raw) return null;
    const s = String(raw).trim();
    const m = s.match(/(\d{2})\.(\d{2})\.(\d{4})\s+(\d{2}):(\d{2}):(\d{2})/);
    if (!m) return null;
    return new Date(+m[3], +m[2]-1, +m[1], +m[4], +m[5], +m[6]);
}

// Relative time formatter
function formatRelativeTime(date) {
    if (!date || isNaN(date)) return '(recently)';
    const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);

    if (diffSec < 60) return '(just now)';
    if (diffSec < 3600) return `(${Math.floor(diffSec / 60)}m ago)`;
    if (diffSec < 86400) return `(${Math.floor(diffSec / 3600)}h ago)`;
    return `(${Math.floor(diffSec / 86400)}d ago)`;
}

// Create or reuse native <dialog> modal
function getOrCreateModal() {
    let dialog = document.getElementById('os-telemetry-modal');
    if (dialog) return dialog;

    dialog = document.createElement('dialog');
    dialog.id = 'os-telemetry-modal';
    dialog.className = 'os-modal';
    dialog.innerHTML = `
        <div class="os-modal-header">
            <div class="os-modal-title-wrap">
                <span class="os-modal-subtitle" id="os-modal-subtitle">DOMAIN TELEMETRY</span>
                <h3 class="os-modal-title" id="os-modal-title">Details</h3>
            </div>
            <button type="button" class="os-modal-close" aria-label="Close">✕</button>
        </div>
        <div class="os-modal-body" id="os-modal-body"></div>
        <div class="os-modal-footer">
            <span>Home OS · Telemetry</span>
            <span id="os-modal-sync">sync: --</span>
        </div>
    `;

    dialog.querySelector('.os-modal-close').addEventListener('click', () => dialog.close());

    dialog.addEventListener('click', (e) => {
        if (e.target === dialog) dialog.close();
    });

    document.body.appendChild(dialog);
    return dialog;
}

// Render sections inside modal and open it
function openTelemetryModal(title, subtitle, sections) {
    const dialog = getOrCreateModal();
    dialog.querySelector('#os-modal-title').innerText = title;
    dialog.querySelector('#os-modal-subtitle').innerText = subtitle;
    dialog.querySelector('#os-modal-sync').innerText = `sync: ${LAST_SYNC_STR || '--'}`;

    const bodyHtml = sections.map(sec => {
        const rowsHtml = sec.rows.map(row => `
            <li class="${row.highlight ? 'is-highlight' : ''}">
                <span class="metric-label">${row.label}</span>
                <span class="val">${row.value}</span>
            </li>
        `).join('');

        return `
            <div class="os-modal-section">
                <div class="os-modal-section-title">${sec.title}</div>
                <ul class="metric-list">${rowsHtml}</ul>
            </div>
        `;
    }).join('');

    dialog.querySelector('#os-modal-body').innerHTML = bodyHtml;
    dialog.showModal();
}

// Register domain details and attach "Details" button to card header
function registerCardModal(key, cardSelector, modalTitle, subtitle, sections) {
    MODAL_REGISTRY[key] = { title: modalTitle, subtitle, sections };

    const card = document.querySelector(cardSelector);
    if (!card) return;

    const header = card.querySelector('h2');
    if (!header) return;

    if (!header.querySelector('.btn-details-toggle')) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-details-toggle';
        btn.innerText = 'Details';

        btn.addEventListener('click', () => {
            const entry = MODAL_REGISTRY[key];
            if (entry) openTelemetryModal(entry.title, entry.subtitle, entry.sections);
        });

        header.appendChild(btn);
    }
}

// Global button in status banner for full system overview
function initGlobalModalButton() {
    const banner = document.querySelector('.status-banner');
    if (!banner || banner.querySelector('#global-details-toggle')) return;

    const btn = document.createElement('button');
    btn.id = 'global-details-toggle';
    btn.type = 'button';
    btn.className = 'btn-details-toggle';
    btn.innerHTML = 'System Telemetry ↗';

    btn.addEventListener('click', () => {
        const allSections = Object.values(MODAL_REGISTRY).flatMap(entry =>
            entry.sections.map(sec => ({
                title: `${entry.title} — ${sec.title}`,
                rows: sec.rows
            }))
        );
        if (allSections.length > 0) {
            openTelemetryModal('Full System Telemetry', 'CONSOLIDATED OVERVIEW', allSections);
        }
    });

    banner.appendChild(btn);
}

// Fetch latest commit SHA from GitHub API
async function loadGitHubBuild() {
    try {
        const res = await fetch('https://github.com', {
            headers: { 'Accept': 'application/vnd.github.v3+json' }
        });
        if (!res.ok) throw new Error(`GitHub API error: ${res.status}`);
        
        const commitData = await res.json();
        const shortSha = commitData.sha.substring(0, 7);
        
        const buildShaElem = document.getElementById('footer-build-sha');
        if (buildShaElem) {
            buildShaElem.innerText = shortSha;
        }
    } catch (e) {
        console.warn('Failed to fetch GitHub build metadata:', e);
    }
}


// Render Material & Resource Accounting (Disposal Summary)
function renderDisposalSummary(recycling) {
    const slot = document.getElementById('disposal-slot');
    if (!slot || !recycling) return;

    const periodBadge = slot.querySelector('.badge-period');
    if (periodBadge && recycling.period) {
        periodBadge.textContent = recycling.period;
    }

    const records = Array.isArray(recycling.disposition_records) ? recycling.disposition_records : [];
    const byResource = {};
    const byPoint = {};

    records.forEach(rec => {
        const qty = Number(rec.quantity) || 0;
        const unit = rec.unit || 'kg';

        const resName = rec.resource_name || 'Unknown';
        if (!byResource[resName]) byResource[resName] = { mass: 0, count: 0, unit };
        byResource[resName].mass += qty;
        byResource[resName].count += 1;

        const ptName = rec.disposal_point_name || 'Не указан';
        if (!byPoint[ptName]) byPoint[ptName] = { mass: 0, count: 0, unit };
        byPoint[ptName].mass += qty;
        byPoint[ptName].count += 1;
    });

    const sortEntries = (map) => Object.entries(map).sort((a, b) => b[1].mass - a[1].mass);
    const formatUnits = (n) => `${n} ${n === 1 ? 'unit' : 'units'}`;

    const resSorted = sortEntries(byResource);
    const ptSorted = sortEntries(byPoint);

    const resTbody = document.getElementById('by-resource');
    if (resTbody) {
        if (resSorted.length === 0) {
            resTbody.innerHTML = '<tr><td colspan="3" style="opacity: 0.6;">No records for this period</td></tr>';
        } else {
            resTbody.innerHTML = resSorted.map(([name, stats], idx) => `
                <tr>
                    <td>${name}</td>
                    <td${idx === 0 ? ' class="text-teal-dark"' : ''}>${stats.mass.toFixed(3)} ${stats.unit}</td>
                    <td>${formatUnits(stats.count)}</td>
                </tr>
            `).join('');
        }
    }

    const ptTbody = document.getElementById('by-point');
    if (ptTbody) {
        if (ptSorted.length === 0) {
            ptTbody.innerHTML = '<tr><td colspan="3" style="opacity: 0.6;">No records for this period</td></tr>';
        } else {
            ptTbody.innerHTML = ptSorted.map(([name, stats]) => `
                <tr>
                    <td>${name}</td>
                    <td>${stats.mass.toFixed(3)} ${stats.unit}</td>
                    <td>${formatUnits(stats.count)}</td>
                </tr>
            `).join('');
        }
    }

    MODAL_REGISTRY['recycling'] = {
        title: 'Material & Resource Accounting',
        subtitle: `DISPOSAL SUMMARY · ${recycling.period || ''}`,
        sections: [
            {
                title: 'By Resource',
                rows: resSorted.map(([name, stats], idx) => ({
                    label: name,
                    value: `${stats.mass.toFixed(3)} ${stats.unit} (${formatUnits(stats.count)})`,
                    highlight: idx === 0
                }))
            },
            {
                title: 'By Disposal Point',
                rows: ptSorted.map(([name, stats]) => ({
                    label: name,
                    value: `${stats.mass.toFixed(3)} ${stats.unit} (${formatUnits(stats.count)})`
                }))
            }
        ]
    };
}

// Load dashboard metrics from JSON
async function loadDashboardMetrics() {
    try {
        const timestamp = Date.now();
        const res = await fetch(`${METRICS_FILE}?v=${timestamp}`, {
            cache: 'no-store',
            headers: { 'Pragma': 'no-cache', 'Cache-Control': 'no-cache' }
        });
        
        if (!res.ok) throw new Error(`HTTP error! status: ${res.status}`);
        
        const data = await res.json();
        console.log('OS Data loaded:', data);

        // 1. Version in status bar
        if (data.version) {
            const verMeta = document.getElementById('version-meta');
            if (verMeta) {
                verMeta.innerText = `${data.version.ver || 'VER-004'} · ${data.version.uvr || 'UVR-044'}`;
            }
        }

        // 2. Sync timestamp from updated_at
        const updatedStr = data.updated_at;
        const parsedDate = parseOSDate(updatedStr);
        
        if (parsedDate && updatedStr) {
            LAST_SYNC_STR = updatedStr;
            const relFormatted = formatRelativeTime(parsedDate);
            
            const liveText = document.getElementById('live-text') || document.getElementById('live-sync-text');
            if (liveText) {
                liveText.innerText = `Living · last sync: ${updatedStr} ${relFormatted}`;
            }

            applyTimestamps();

            const footerTechLine = document.getElementById('footer-tech-line');
            if (footerTechLine) {
                footerTechLine.innerHTML = `● auto-updated: ${updatedStr} | build <span id="footer-build-sha">112bf30</span>`;
            }
        }

        // 3. Digital Core + Receipts Modal
        if (data.digital) {
            const dig = data.digital;
            const txCountElem = document.getElementById('tx-count');
            if (txCountElem) txCountElem.innerText = Number(dig.transactions || 0).toLocaleString('en-US');
            
            const digCard = document.querySelector('.card.digital');
            if (digCard) {
                const digVals = digCard.querySelectorAll('.val');
                if (digVals.length >= 4) {
                    digVals[1].innerText = Number(dig.balance_snapshots || 0).toLocaleString('en-US');
                    digVals[2].innerText = Number(dig.verified_states || 0).toLocaleString('en-US');
                    digVals[3].innerText = Number(dig.pwa_staging_flow || 0).toLocaleString('en-US');
                }
            }

            const digitalSections = [
                {
                    title: 'Ledger & State Integrity',
                    rows: [
                        { label: 'Transactions (public.transactions)', value: Number(dig.transactions || 0).toLocaleString('en-US') },
                        { label: 'Balance Snapshots', value: Number(dig.balance_snapshots || 0).toLocaleString('en-US') },
                        { label: 'Verified States', value: Number(dig.verified_states || 0).toLocaleString('en-US') },
                        { label: 'PWA Staging Flow', value: Number(dig.pwa_staging_flow || 0).toLocaleString('en-US') }
                    ]
                }
            ];

            if (dig.receipts) {
                const total = Number(dig.receipts.total_count || 0);
                const withBlob = Number(dig.receipts.with_blob_count || 0);
                const linked = Number(dig.receipts.linked_to_ledger_count || 0);
                const expTotal = Number(dig.receipts.expense_tx_total || 0);
                const expConfirmed = Number(dig.receipts.expense_tx_confirmed || 0);

                const blobPct = total > 0 ? Math.round((withBlob / total) * 100) : 0;
                const expenseCoveragePct = expTotal > 0 ? ((expConfirmed / expTotal) * 100).toFixed(1) : '0.0';

                digitalSections.push({
                    title: 'Receipts & Expense Verification',
                    rows: [
                        {
                            label: 'Receipts in DB (processing.receipts)',
                            value: total.toLocaleString('en-US')
                        },
                        {
                            label: 'BLOB Confirmed (source_file_blobs)',
                            value: `${withBlob.toLocaleString('en-US')} (${blobPct}%)`
                        },
                        {
                            label: 'Receipts Linked to Transactions',
                            value: linked.toLocaleString('en-US')
                        },
                        {
                            label: 'Expense Transactions Confirmed',
                            value: `${expConfirmed.toLocaleString('en-US')} / ${expTotal.toLocaleString('en-US')} (${expenseCoveragePct}%)`,
                            highlight: true
                        }
                    ]
                });
            }


            registerCardModal('digital', '.card.digital', 'Digital (Core & Ledger)', 'CORE TELEMETRY & RECEIPTS', digitalSections);
        }

        // 4. Gardening Modal
        if (data.gardening) {
            const gar = data.gardening;
            const garCard = document.querySelector('.card.gardening');
            if (garCard) {
                const garVals = garCard.querySelectorAll('.val');
                if (garVals.length >= 4) {
                    garVals[0].innerText = `${gar.total_flowers || 0} units`;
                    garVals[1].innerText = `${gar.flowering_count || 0} units`;
                    garVals[2].innerText = `${gar.seeds_germinating || 0} units`;
                    garVals[3].innerText = `${gar.free_const_boxes_count || 0} units`;
                }
            }

            registerCardModal('gardening', '.card.gardening', 'Gardening', 'BOTANICAL & CONTAINERS TELEMETRY', [
                {
                    title: 'Flora Status',
                    rows: [
                        { label: 'Total Flowers', value: `${gar.total_flowers || 0} units` },
                        { label: 'Flowering Count', value: `${gar.flowering_count || 0} units` },
                        { label: 'Seeds Germinating', value: `${gar.seeds_germinating || 0} units` }
                    ]
                },
                {
                    title: 'Containers & Care Alerts',
                    rows: [
                        { label: 'Free Construction Boxes', value: `${gar.free_const_boxes_count || 0} units` },
                        { label: 'Free Seedling Boxes', value: `${gar.free_seedling_boxes_count || 0} units` },
                        { label: 'Free Transplant Boxes', value: `${gar.free_transplant_boxes_count || 0} units` },
                        {
                            label: 'Active Care Alerts',
                            value: `${gar.active_alerts_count || 0}`,
                            highlight: Number(gar.active_alerts_count || 0) > 0
                        }
                    ]
                }
            ]);
        }

        // 5. Repair & DIY Modal
        if (data.repair) {
            const rep = data.repair;
            const repCard = document.querySelector('.card.repair');
            if (repCard) {
                const repVals = repCard.querySelectorAll('.val');
                if (repVals.length >= 4) {
                    repVals[0].innerText = rep.total_projects || 0;
                    repVals[1].innerText = rep.completed_projects || 0;
                    repVals[2].innerText = rep.planning_projects || 0;
                    repVals[3].innerText = rep.outsourced_count || 0;
                }
            }

            registerCardModal('repair', '.card.repair', 'Repair & DIY', 'WORKSHOP & LIFECYCLE METRICS', [
                {
                    title: 'Project Pipeline',
                    rows: [
                        { label: 'Total Projects', value: rep.total_projects || 0 },
                        { label: 'Completed Projects', value: rep.completed_projects || 0 },
                        { label: 'Planning Projects', value: rep.planning_projects || 0 }
                    ]
                },
                {
                    title: 'Outsourcing & Lifecycle',
                    rows: [
                        { label: 'Outsourced Count', value: rep.outsourced_count || 0 },
                        { label: 'Outsource Share', value: `${rep.outsource_share_percent || 0}%`, highlight: true },
                        { label: 'Disposed / Written-off', value: `${rep.disposed_count || 0} units` }
                    ]
                }
            ]);
        }

        // 6. Textile Modal
        if (data.textile) {
            const tex = data.textile;
            const texCard = document.querySelector('.card.textile');
            if (texCard) {
                const texVals = texCard.querySelectorAll('.val');
                if (texVals.length >= 3) {
                    texVals[0].innerText = Number(tex.projects_implemented || 0).toLocaleString('en-US');
                    texVals[1].innerText = Number(tex.finished_products || 0).toLocaleString('en-US');
                    texVals[2].innerText = `${tex.material_consumption_m || 0} running m`;
                }
            }

            const items = Number(tex.finished_products || 0);
            const meters = Number(tex.material_consumption_m || 0);
            const avgPerItem = items > 0 ? (meters / items).toFixed(2) : '0.00';

            registerCardModal('textile', '.card.textile', 'Textile', 'PRODUCTION & MATERIAL TELEMETRY', [
                {
                    title: 'Output & Consumption',
                    rows: [
                        { label: 'Implemented Projects', value: Number(tex.projects_implemented || 0).toLocaleString('en-US') },
                        { label: 'Finished Products', value: Number(tex.finished_products || 0).toLocaleString('en-US') },
                        { label: 'Material Consumption', value: `${meters} running m` },
                        { label: 'Avg. Fabric per Product', value: `${avgPerItem} m / unit`, highlight: true }
                    ]
                }
            ]);
        }
        // 7. Recycling / Disposal Summary
        if (data.recycling) {
            renderDisposalSummary(data.recycling);
        }


        // Initialize global telemetry button in top status banner
        initGlobalModalButton();
    } catch (e) {
        console.warn('Error loading dashboard metrics from JSON:', e);
        const textElem = document.getElementById('live-text') || document.getElementById('live-sync-text');
        if (textElem) {
            textElem.innerText = 'Living · error';
        }
    }
}

// Run on startup sequentially after partial load
document.addEventListener("DOMContentLoaded", async () => {
    const slot = document.getElementById("disposal-slot");
    if (slot) {
        try {
            const resp = await fetch(`partials/disposal-table.html?v=${Date.now()}`);
            if (resp.ok) {
                slot.innerHTML = await resp.text();
            }
        } catch (e) {
            console.error("Failed to load disposal-table partial:", e);
        }
    }
    await loadDashboardMetrics();
    loadGitHubBuild();
});

// Unregister stale service workers
if ('serviceWorker' in navigator) {
    navigator.serviceWorker.getRegistrations().then(rs => rs.forEach(r => r.unregister()));
}
