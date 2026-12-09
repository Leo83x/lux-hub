/* LUX — Premium SaaS Operational Console */

const state = {
  activeModule: 'overview',
  rbacRole: 'manager',
  rbacRcaId: null,
  metrics: null,
  rcas: [],
  centrals: [],
  contacts: [],
  reviews: [],
  reviewStatusFilter: 'pending',
  leads: [],
  selectedLeadId: null,
  leadMessages: [],
  activeDossier: null,
  finops: null,
  sales: [],
  audit: [],
  ownershipHistory: [],
  csvHeaders: [],
  csvRows: [],
  csvMapping: {},
};

const MODULE_META = {
  overview: {
    title: 'Visão Geral Executiva',
    subtitle: 'Monitoramento em tempo real de saneamento cadastral, propriedade de RCAs e conversão SDR',
  },
  sanitization: {
    title: 'Saneamento & Inteligência Cadastral',
    subtitle: 'Validação determinística E.164, detecção anti-colisão de RCAs, centrais legítimas e importação mapeada',
  },
  reviews: {
    title: 'Fila de Revisão Humana (Human-in-the-Loop)',
    subtitle: 'Comparação visual lado a lado de conflitos cadastrais sem sobrescrita automática por coincidência',
  },
  contacts: {
    title: 'Contatos, Carteira & Visão 360º',
    subtitle: 'Governança de propriedade comercial, vínculos empresariais, compliance WhatsApp e linha do tempo',
  },
  sdr: {
    title: 'Central SDR, WhatsApp Business & Vendas',
    subtitle: 'Atendimento omnichannel idempotente, tarifação transparente, transbordo humano e atribuição em 3 papéis',
  },
  audit: {
    title: 'Auditoria Imutável & Exportação',
    subtitle: 'Rastreabilidade completa de decisões operacionais, transferências de carteira e conformidade LGPD',
  },
};

const CLS_META = {
  valid_unique: { label: 'Válido Único', badge: 'badge-ok', color: '#10b981' },
  legitimate_central: { label: 'Central Legítima', badge: 'badge-info', color: '#0ea5e9' },
  ambiguous_shared_phone: { label: 'Conflito Empresas', badge: 'badge-danger', color: '#ef4444' },
  rca_phone: { label: 'Telefone de RCA', badge: 'badge-purple', color: '#8b5cf6' },
  duplicate_same_company: { label: 'Duplicado Empresa', badge: 'badge-warn', color: '#f59e0b' },
  invalid: { label: 'Inválido', badge: 'badge-neutral', color: '#64748b' },
};

/* =========================================================================
   THEME MANAGEMENT (Dark Default | Light | Auto OS Preference)
   ========================================================================= */
const THEME_STORAGE_KEY = 'lux_theme_preference';

function getStoredThemePreference() {
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'dark' || saved === 'light') return saved;
  } catch { /* ignore storage errors */ }
  return 'dark'; // Preserve Dark Mode as default for new users
}

function resolveEffectiveTheme(pref) {
  return pref === 'light' ? 'light' : 'dark';
}

function syncThemeSwitcherUI(pref) {
  document.querySelectorAll('.theme-opt').forEach(btn => {
    const isActive = btn.dataset.themeOpt === pref;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-checked', isActive ? 'true' : 'false');
    btn.tabIndex = isActive ? 0 : -1;
  });
}

function applyThemePreference(pref) {
  const effective = resolveEffectiveTheme(pref);
  document.documentElement.setAttribute('data-theme', effective);
  document.documentElement.setAttribute('data-theme-pref', pref);
  syncThemeSwitcherUI(pref);
}

function setThemePreference(pref) {
  const validPref = pref === 'light' ? 'light' : 'dark';
  try {
    localStorage.setItem(THEME_STORAGE_KEY, validPref);
  } catch { /* ignore */ }
  applyThemePreference(validPref);
}

const ACTION_LABELS = {
  contact_sanitized: 'Contato saneado e classificado',
  review_resolved: 'Conflito cadastral decidido na revisão',
  lead_processed: 'Lead processado no pipeline idempotente',
  whatsapp_outbound_sent: 'Mensagem WhatsApp oficial enviada',
  whatsapp_inbound_received: 'Mensagem WhatsApp recebida do cliente',
  whatsapp_opt_out: 'Bloqueio imediato de Opt-Out registrado',
  whatsapp_opt_in_updated: 'Status de Opt-In atualizado',
  sale_attributed: 'Venda convertida com atribuição em 3 papéis',
  ownership_transferred: 'Propriedade de carteira RCA transferida',
  rca_created: 'Representante Comercial (RCA) cadastrado',
  central_created: 'Central telefônica legítima homologada',
  lead_handoff_escalate_to_human: 'Lead escalado para fila humana',
  lead_handoff_claim_by_operator: 'Atendimento humano assumido por operador',
  lead_handoff_return_to_sdr: 'Atendimento devolvido ao SDR IA',
  lead_sla_breach_rescued: 'SLA expirado resgatado pela Central (carteira RCA preservada)',
  whatsapp_template_created: 'Template corporativo WhatsApp homologado',
  whatsapp_budget_updated: 'Política orçamentária FinOps atualizada',
};

const WA_PRICING_BR = {
  SERVICE: 0.16,
  UTILITY: 0.05,
  AUTHENTICATION: 0.18,
  MARKETING: 0.34,
};

const LUX_CSV_FIELDS = [
  { key: 'company_name', label: 'Empresa Cliente *', aliases: ['company_name', 'empresa', 'razao_social', 'cliente', 'organization'] },
  { key: 'company_cnpj', label: 'CNPJ', aliases: ['company_cnpj', 'cnpj', 'cnpj_cliente', 'documento', 'tax_id'] },
  { key: 'brand', label: 'Marca', aliases: ['brand', 'marca', 'unidade'] },
  { key: 'contact_name', label: 'Nome do Contato *', aliases: ['contact_name', 'contato', 'nome', 'nome_comprador', 'comprador', 'name'] },
  { key: 'role', label: 'Cargo', aliases: ['role', 'cargo', 'departamento', 'funcao'] },
  { key: 'email', label: 'E-mail', aliases: ['email', 'e-mail', 'email_contato'] },
  { key: 'phone', label: 'Telefone *', aliases: ['phone', 'telefone', 'celular', 'whatsapp', 'telefone_comercial', 'fone'] },
  { key: 'rca_code', label: 'Código RCA', aliases: ['rca_code', 'rca', 'cod_rep', 'cod_representante', 'representante'] },
  { key: 'opt_in', label: 'Opt-In WhatsApp', aliases: ['opt_in', 'optin', 'aceite_wa', 'aceite_whatsapp', 'consentimento'] },
  { key: 'opt_in_source', label: 'Origem Opt-In', aliases: ['opt_in_source', 'origem_aceite', 'fonte_optin', 'source'] },
];

/* Utilities */
function esc(val) {
  if (val === null || val === undefined) return '';
  return String(val)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function fmtBRL(num) {
  return Number(num || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function fmtCNPJ(cnpj) {
  if (!cnpj) return '—';
  const d = String(cnpj).replace(/\D/g, '');
  if (d.length !== 14) return cnpj;
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
}

function fmtDate(iso) {
  if (!iso) return '—';
  try {
    const dt = new Date(iso);
    return dt.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
  } catch {
    return iso;
  }
}

function initials(name) {
  const parts = String(name || 'LX').trim().split(/\s+/);
  return ((parts[0]?.[0] || '') + (parts[1]?.[0] || parts[0]?.[1] || '')).toUpperCase();
}

function clsBadge(cls) {
  const m = CLS_META[cls] || { label: cls || 'Pendente', badge: 'badge-neutral' };
  return `<span class="badge ${m.badge}">${esc(m.label)}</span>`;
}

function leadStatusBadge(status) {
  const map = {
    converted: ['Convertido em Venda', 'badge-ok'],
    qualified_and_distributed: ['Qualificado & Distribuído', 'badge-info'],
    distributed: ['Em Qualificação SDR', 'badge-neutral'],
    exception_human_handoff: ['Fila Transbordo Humano', 'badge-danger'],
    in_human_attendance: ['Em Atendimento Humano', 'badge-warn'],
  };
  const [lbl, cls] = map[status] || [status, 'badge-neutral'];
  return `<span class="badge ${cls}">${esc(lbl)}</span>`;
}

function emptyStateHTML(title, desc, btnLabel = null, btnAction = null) {
  return `
    <div class="empty-state">
      <div class="empty-icon">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M8 12h8"/></svg>
      </div>
      <h4>${esc(title)}</h4>
      <p>${esc(desc)}</p>
      ${btnLabel ? `<button class="btn btn-secondary btn-sm" onclick="${btnAction}">${esc(btnLabel)}</button>` : ''}
    </div>`;
}

function showToast(title, message = '', type = 'ok') {
  const container = document.getElementById('toast-container');
  const item = document.createElement('div');
  item.className = `toast-item ${type}`;
  item.innerHTML = `
    <div>
      <div class="toast-title">${esc(title)}</div>
      ${message ? `<div class="toast-msg">${esc(message)}</div>` : ''}
    </div>
    <button class="icon-btn" style="width:24px;height:24px;border:none;background:transparent;" onclick="this.parentElement.remove()">✕</button>
  `;
  container.appendChild(item);
  setTimeout(() => {
    if (item.parentElement) item.remove();
  }, 4800);
}

async function api(path, options = {}) {
  const rbacHeaders = { 'X-Lux-Role': state.rbacRole || 'manager' };
  if (state.rbacRole === 'rca' && state.rbacRcaId) {
    rbacHeaders['X-Lux-RCA-Id'] = String(state.rbacRcaId);
  }
  const res = await fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...rbacHeaders,
      ...(options.headers || {}),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Falha na requisição (${res.status})`);
  }
  return data;
}

function handleRBACChange(rawVal) {
  if (rawVal.startsWith('rca:')) {
    state.rbacRole = 'rca';
    state.rbacRcaId = Number(rawVal.split(':')[1]);
  } else {
    state.rbacRole = rawVal === 'central' ? 'central' : 'manager';
    state.rbacRcaId = null;
  }
  renderRBACBanner();
  loadAll();
}

function renderRBACBanner() {
  const slot = document.getElementById('rbac-banner-slot');
  if (!slot) return;
  if (state.rbacRole === 'manager') {
    slot.innerHTML = '';
    return;
  }
  if (state.rbacRole === 'central') {
    slot.innerHTML = `
      <div class="rbac-banner warn">
        <div>
          <strong>Modo Atendimento Central Ativo (RBAC):</strong>
          Permissão liberada para operar conversas SDR, transbordos humanos e resgate de SLA.
          <strong>Transferência ou sobrescrita de carteira RCA bloqueada por governança.</strong>
        </div>
        <button class="btn btn-secondary btn-sm" onclick="handleRBACChange('manager')">Voltar à Visão Diretoria</button>
      </div>`;
    return;
  }
  const rcaObj = state.rcas.find(r => r.id === state.rbacRcaId);
  const rcaTitle = rcaObj ? `${rcaObj.name} (${rcaObj.code})` : `RCA #${state.rbacRcaId}`;
  slot.innerHTML = `
    <div class="rbac-banner">
      <div>
        <strong>Isolamento LGPD de Carteira Ativo — ${esc(rcaTitle)}:</strong>
        Exibindo exclusivamente contatos, oportunidades e comissões pertencentes à sua carteira. Fila global de revisão e carteiras de terceiros ocultas.
      </div>
      <button class="btn btn-secondary btn-sm" onclick="handleRBACChange('manager')">Voltar à Visão Diretoria</button>
    </div>`;
}

/* Sidebar & Navigation */
function navigateTo(modId) {
  state.activeModule = modId;
  document.querySelectorAll('.nav-item').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.mod === modId);
  });
  document.querySelectorAll('.module-panel').forEach(panel => {
    panel.classList.toggle('active', panel.id === `mod-${modId}`);
  });
  const meta = MODULE_META[modId] || MODULE_META.overview;
  document.getElementById('page-title').textContent = meta.title;
  document.getElementById('page-subtitle').textContent = meta.subtitle;
  closeMobileNav();
}

function toggleSidebar() {
  document.body.classList.toggle('sidebar-collapsed');
  localStorage.setItem('lux_sidebar_collapsed', document.body.classList.contains('sidebar-collapsed') ? '1' : '0');
}

function handleMenuButton() {
  if (window.innerWidth <= 960) {
    document.body.classList.toggle('mobile-nav-open');
  } else {
    toggleSidebar();
  }
}

function closeMobileNav() {
  document.body.classList.remove('mobile-nav-open');
}

function openModal(id) {
  populateSelectDropdowns();
  if (id === 'modal-sale') updateSaleCommissionPreview();
  document.getElementById(id).classList.add('open');
}

function closeModal(id) {
  document.getElementById(id).classList.remove('open');
}

function closeDrawer360() {
  document.getElementById('drawer-360').classList.remove('open');
}

/* Data Loading */
async function loadAll(notify = false) {
  const icon = document.getElementById('refresh-icon');
  if (icon) icon.classList.add('spin');
  try {
    const [metrics, rcas, centrals, contacts, reviews, leads, sales, audit, ownership, finops] = await Promise.all([
      api('/api/dashboard/metrics'),
      api('/api/rcas'),
      api('/api/centrals'),
      api('/api/contacts'),
      api(`/api/reviews?status=${encodeURIComponent(state.reviewStatusFilter)}`),
      api('/api/sdr/leads'),
      api('/api/sales'),
      api(buildAuditQueryURL()),
      api('/api/ownership-history'),
      api('/api/whatsapp/finops'),
    ]);

    state.metrics = metrics;
    state.rcas = rcas;
    state.centrals = centrals;
    state.contacts = contacts;
    state.reviews = reviews;
    state.leads = leads;
    state.sales = sales;
    state.audit = audit;
    state.ownershipHistory = ownership;
    state.finops = finops;

    if (!state.selectedLeadId && leads.length > 0) {
      state.selectedLeadId = leads[0].id;
    } else if (state.selectedLeadId && !leads.some(l => l.id === state.selectedLeadId)) {
      state.selectedLeadId = leads[0]?.id || null;
    }

    updateNavBadges(metrics);
    populateSelectDropdowns();

    renderOverview();
    renderSanitizationModule();
    renderReviewsList();
    renderContactsModule();
    await renderSDRModule();
    renderAuditModule();

    if (notify) showToast('Painel sincronizado', 'Todos os indicadores e filas foram atualizados.');
  } catch (err) {
    showToast('Erro ao carregar dados', err.message, 'error');
  } finally {
    if (icon) icon.classList.remove('spin');
  }
}

function updateNavBadges(m) {
  const revBadge = document.getElementById('nav-badge-reviews');
  if (m.pending_reviews > 0) {
    revBadge.style.display = 'inline-block';
    revBadge.textContent = m.pending_reviews;
  } else {
    revBadge.style.display = 'none';
  }

  const sdrBadge = document.getElementById('nav-badge-sdr');
  if (m.human_handoffs > 0) {
    sdrBadge.style.display = 'inline-block';
    sdrBadge.textContent = m.human_handoffs;
  } else {
    sdrBadge.style.display = 'none';
  }
}

function populateSelectDropdowns() {
  const rcaOptionsEmpty = `<option value="">-- Sem RCA / Carteira Livre --</option>` +
    state.rcas.map(r => `<option value="${r.id}">${esc(r.code)} — ${esc(r.name)} (${esc(r.region || 'Geral')})</option>`).join('');
  const rcaOptionsReq = state.rcas.length
    ? state.rcas.map(r => `<option value="${r.id}">${esc(r.code)} — ${esc(r.name)}</option>`).join('')
    : `<option value="">Cadastre um RCA primeiro</option>`;

  const elResRca = document.getElementById('mres-rca-id');
  if (elResRca) elResRca.innerHTML = rcaOptionsReq;

  const elTrRca = document.getElementById('mtr-rca-id');
  if (elTrRca) elTrRca.innerHTML = rcaOptionsEmpty;

  const elSaleRca = document.getElementById('msale-rca-id');
  if (elSaleRca) elSaleRca.innerHTML = rcaOptionsEmpty;

  const elFilterRca = document.getElementById('contacts-rca-select-filter');
  if (elFilterRca) {
    const curr = elFilterRca.value;
    elFilterRca.innerHTML = `<option value="">Todos os RCAs</option>` +
      state.rcas.map(r => `<option value="${r.id}">${esc(r.code)} — ${esc(r.name)}</option>`).join('');
    elFilterRca.value = curr;
  }

  const elRbac = document.getElementById('rbac-role-select');
  if (elRbac) {
    const activeVal = state.rbacRole === 'rca' && state.rbacRcaId ? `rca:${state.rbacRcaId}` : state.rbacRole;
    elRbac.innerHTML =
      `<option value="manager">Visão: Diretoria (Admin)</option>` +
      `<option value="central">Visão: Atendimento Central</option>` +
      state.rcas.map(r => `<option value="rca:${r.id}">Visão RCA: ${esc(r.code)} (${esc(r.name)})</option>`).join('');
    elRbac.value = activeVal;
  }
  renderRBACBanner();

  const elSaleLead = document.getElementById('msale-lead-id');
  if (elSaleLead) {
    const currLead = elSaleLead.value;
    elSaleLead.innerHTML = state.leads.length
      ? state.leads.map(l => `<option value="${l.id}">#${l.id} — ${esc(l.raw_name)} (${esc(l.brand)})</option>`).join('')
      : `<option value="">Nenhum lead disponível</option>`;
    if (currLead && state.leads.some(l => String(l.id) === String(currLead))) {
      elSaleLead.value = currLead;
    } else if (state.selectedLeadId) {
      elSaleLead.value = String(state.selectedLeadId);
    }
    syncSaleDefaultRCA();
  }
}

/* =========================================================================
   1. VISÃO GERAL
   ========================================================================= */
function renderOverview() {
  const m = state.metrics;
  if (!m) return;
  const dq = m.data_quality || {};
  const convRate = m.leads > 0 ? Math.round((m.lead_funnel.converted / m.leads) * 100) : 0;
  const ownerPct = m.contacts > 0 ? Math.round((dq.assigned_contacts / m.contacts) * 100) : 0;

  const kpis = [
    {
      label: 'Índice de Saúde Cadastral',
      value: `${dq.health_score ?? 100}%`,
      chip: `${dq.clean_phones || 0}/${m.contacts} verificados`,
      chipCls: dq.health_score >= 70 ? 'up' : 'warn',
      foot: `${m.companies} empresas • ${m.rcas} RCAs`,
      pct: dq.health_score ?? 100,
      iconCls: 'cyan',
      svg: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    },
    {
      label: 'Cobertura de Carteira RCA',
      value: `${ownerPct}%`,
      chip: `${dq.assigned_contacts || 0} atribuídos`,
      chipCls: ownerPct >= 65 ? 'up' : 'info',
      foot: `${dq.opt_in_contacts || 0} com Opt-In ativo`,
      pct: ownerPct,
      iconCls: '',
      svg: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>',
    },
    {
      label: 'Pendências de Revisão',
      value: m.pending_reviews,
      chip: m.high_severity_reviews > 0 ? `${m.high_severity_reviews} alta prioridade` : 'Fila sob controle',
      chipCls: m.high_severity_reviews > 0 ? 'danger' : 'up',
      foot: `${m.resolved_reviews} casos já decididos`,
      pct: (m.pending_reviews + m.resolved_reviews) > 0
        ? Math.round((m.resolved_reviews / (m.pending_reviews + m.resolved_reviews)) * 100)
        : 100,
      iconCls: m.pending_reviews > 0 ? 'amber' : 'green',
      svg: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    },
    {
      label: 'Receita & Conversão SDR',
      value: fmtBRL(m.sales_total_brl),
      chip: `${convRate}% conversão (${m.sales_count} vendas)`,
      chipCls: 'up',
      foot: `Comissões: ${fmtBRL(m.commissions_total_brl)} • WA: ${fmtBRL(m.whatsapp_cost_brl)}`,
      pct: Math.min(100, Math.max(12, convRate)),
      iconCls: 'green',
      svg: '<line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
    },
  ];

  document.getElementById('overview-kpis').innerHTML = kpis.map(k => `
    <div class="kpi-card">
      <div class="kpi-top">
        <span class="kpi-label">${esc(k.label)}</span>
        <div class="kpi-icon ${k.iconCls}">
          <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2">${k.svg}</svg>
        </div>
      </div>
      <div class="kpi-value">${esc(k.value)}</div>
      <div class="kpi-spark"><div class="kpi-spark-bar" style="width:${k.pct}%"></div></div>
      <div class="kpi-foot">
        <span class="trend-chip ${k.chipCls}">${esc(k.chip)}</span>
        <span style="color:var(--text-muted); font-size:0.72rem;">${esc(k.foot)}</span>
      </div>
    </div>
  `).join('');

  renderSanitizationChart(m);
  renderFunnelChart(m);
  renderOverviewAlerts();
  renderOverviewActivities();
}

function renderSanitizationChart(m) {
  const el = document.getElementById('chart-sanitization');
  const list = m.phone_classifications || [];
  const total = list.reduce((acc, x) => acc + x.count, 0);

  if (total === 0) {
    el.innerHTML = emptyStateHTML(
      'Base aguardando saneamento',
      'Carregue os dados de demonstração ou importe um CSV para visualizar o diagnóstico gráfico.',
      'Popular Dados Demo',
      'seedDemo()'
    );
    return;
  }

  const r = 64;
  const circ = 2 * Math.PI * r;
  let offset = 0;

  const circles = list.map(item => {
    const meta = CLS_META[item.classification] || { color: '#64748b', label: item.classification };
    const frac = item.count / total;
    const len = frac * circ;
    const pct = Math.round(frac * 100);
    const svgSeg = `<circle class="donut-segment" cx="87.5" cy="87.5" r="${r}" fill="transparent" stroke="${meta.color}" stroke-width="18"
      stroke-dasharray="${len} ${circ - len}" stroke-dashoffset="${-offset}" transform="rotate(-90 87.5 87.5)"><title>${esc(meta.label)}: ${item.count} (${pct}%)</title></circle>`;
    offset += len;
    return svgSeg;
  }).join('');

  const legend = list.map(item => {
    const meta = CLS_META[item.classification] || { color: '#64748b', label: item.classification };
    const pct = Math.round((item.count / total) * 100);
    return `
      <div class="legend-row">
        <div class="legend-left">
          <span class="legend-dot" style="background:${meta.color}"></span>
          <span>${esc(meta.label)}</span>
        </div>
        <div>
          <strong>${item.count}</strong>
          <span style="color:var(--text-muted); margin-left:4px;">(${pct}%)</span>
        </div>
      </div>`;
  }).join('');

  el.innerHTML = `
    <div class="donut-layout">
      <div class="donut-wrap">
        <svg width="175" height="175" viewBox="0 0 175 175" role="img" aria-label="Gráfico de distribuição de saneamento">
          <circle class="donut-track" cx="87.5" cy="87.5" r="${r}" fill="transparent" stroke-width="18" />
          ${circles}
        </svg>
        <div class="donut-center">
          <span class="donut-center-val">${total}</span>
          <span class="donut-center-lbl">Telefones</span>
        </div>
      </div>
      <div class="legend-list">${legend}</div>
    </div>`;
}

function renderFunnelChart(m) {
  const el = document.getElementById('chart-funnel');
  const f = m.lead_funnel || {};
  if (!f.received) {
    el.innerHTML = emptyStateHTML(
      'Nenhum lead no funil SDR',
      'Simule a entrada de um lead via webhook idempotente ou popule os dados de demonstração.',
      'Simular Lead',
      "openModal('modal-lead')"
    );
    return;
  }

  const base = Math.max(f.received, 1);
  const stages = [
    { label: '1. Oportunidades Recebidas (Idempotentes)', val: f.received, pct: 100, grad: 'linear-gradient(90deg, #3b82f6, #60a5fa)' },
    { label: '2. Identificados & Distribuídos a RCA', val: f.distributed, pct: Math.round((f.distributed / base) * 100), grad: 'linear-gradient(90deg, #0ea5e9, #38bdf8)' },
    { label: '3. Qualificados com Intenção Comercial', val: f.qualified, pct: Math.round((f.qualified / base) * 100), grad: 'linear-gradient(90deg, #6366f1, #818cf8)' },
    { label: '4. Vendas Convertidas & Atribuídas', val: f.converted, pct: Math.round((f.converted / base) * 100), grad: 'linear-gradient(90deg, #10b981, #34d399)' },
    { label: 'Exceções em Transbordo Humano', val: f.human_handoff, pct: Math.round((f.human_handoff / base) * 100), grad: 'linear-gradient(90deg, #ef4444, #f87171)' },
  ];

  el.innerHTML = `<div class="funnel-list">` + stages.map(s => `
    <div class="funnel-stage">
      <div class="funnel-meta">
        <span style="color:var(--text-secondary); font-weight:500;">${esc(s.label)}</span>
        <span><strong>${s.val}</strong> <span style="color:var(--text-muted);">(${s.pct}%)</span></span>
      </div>
      <div class="funnel-track">
        <div class="funnel-fill" style="width:${Math.max(s.val > 0 ? 6 : 0, s.pct)}%; background:${s.grad};"></div>
      </div>
    </div>
  `).join('') + `</div>`;
}

function renderOverviewAlerts() {
  const el = document.getElementById('overview-alerts');
  const alerts = [];

  state.leads
    .filter(l => l.status === 'exception_human_handoff')
    .slice(0, 3)
    .forEach(l => {
      alerts.push({
        cls: 'high',
        badge: '<span class="badge badge-danger">Transbordo Humano</span>',
        title: `Lead #${l.id} — ${l.raw_name}`,
        desc: `Exceção: ${l.exception_reason || 'Solicitação de atendimento humano'}`,
        btn: 'Atender',
        action: `openLeadInSDR(${l.id})`,
      });
    });

  state.reviews
    .filter(r => r.status === 'pending')
    .slice(0, 3)
    .forEach(r => {
      alerts.push({
        cls: r.severity === 'high' ? 'high' : 'warn',
        badge: `<span class="badge ${r.severity === 'high' ? 'badge-danger' : 'badge-warn'}">${esc(r.case_type)}</span>`,
        title: `Revisão #${r.id}`,
        desc: r.summary,
        btn: 'Comparar',
        action: `navigateTo('reviews')`,
      });
    });

  if (!alerts.length) {
    el.innerHTML = emptyStateHTML('Operação sem alertas críticos', 'Nenhuma fila de transbordo humano ou conflito cadastral pendente no momento.');
    return;
  }

  el.innerHTML = alerts.slice(0, 5).map(a => `
    <div class="alert-item ${a.cls}">
      <div>
        <div style="margin-bottom:4px;">${a.badge} <strong style="margin-left:6px; font-size:0.84rem;">${esc(a.title)}</strong></div>
        <div style="font-size:0.79rem; color:var(--text-secondary);">${esc(a.desc)}</div>
      </div>
      <button class="btn btn-secondary btn-sm" onclick="${a.action}">${esc(a.btn)}</button>
    </div>
  `).join('');
}

function renderOverviewActivities() {
  const el = document.getElementById('overview-activities');
  const recent = state.audit.slice(0, 6);
  if (!recent.length) {
    el.innerHTML = emptyStateHTML('Sem atividades recentes', 'As ações do motor aparecerão aqui em tempo real.');
    return;
  }

  el.innerHTML = recent.map(a => `
    <div class="activity-item">
      <span class="activity-dot"></span>
      <div style="flex:1; min-width:0;">
        <div style="display:flex; justify-content:space-between; gap:8px;">
          <strong style="font-size:0.83rem;">${esc(ACTION_LABELS[a.action] || a.action)}</strong>
          <span style="font-size:0.73rem; color:var(--text-muted); white-space:nowrap;">${fmtDate(a.created_at)}</span>
        </div>
        <div style="font-size:0.76rem; color:var(--text-muted);">
          Ator: <span style="color:var(--text-secondary);">${esc(a.actor)}</span> • Ref: ${esc(a.entity_type)} #${esc(a.entity_id)}
        </div>
      </div>
    </div>
  `).join('');
}

/* =========================================================================
   2. SANEAMENTO & CADASTROS (Tabelas + CSV Column Mapper)
   ========================================================================= */
function switchSanSubtab(subId, btnEl) {
  document.querySelectorAll('#mod-sanitization .subtab-btn').forEach(b => b.classList.remove('active'));
  btnEl.classList.add('active');
  ['records', 'import', 'rcas', 'centrals'].forEach(k => {
    document.getElementById(`san-sub-${k}`).style.display = k === subId ? 'block' : 'none';
  });
}

function renderSanitizationModule() {
  const m = state.metrics || {};
  const dq = m.data_quality || {};
  const total = m.contacts || 0;
  const cleanPct = total > 0 ? Math.round((dq.clean_phones / total) * 100) : 100;
  const rcaPct = total > 0 ? Math.round((dq.assigned_contacts / total) * 100) : 0;
  const optPct = total > 0 ? Math.round((dq.opt_in_contacts / total) * 100) : 0;

  document.getElementById('sanitization-quality-strip').innerHTML = `
    <div class="glass-card" style="padding:13px 16px;">
      <div class="kpi-label">Score Geral da Base</div>
      <div style="font-size:1.35rem; font-weight:800; color:var(--accent-bright); margin-top:2px;">${dq.health_score ?? 100}/100</div>
    </div>
    <div class="glass-card" style="padding:13px 16px;">
      <div class="kpi-label">Telefones Limpos E.164</div>
      <div class="text-success" style="font-size:1.35rem; font-weight:800; margin-top:2px;">${cleanPct}% <span style="font-size:0.76rem; color:var(--text-muted); font-weight:500;">(${dq.clean_phones || 0}/${total})</span></div>
    </div>
    <div class="glass-card" style="padding:13px 16px;">
      <div class="kpi-label">Propriedade RCA Definida</div>
      <div style="font-size:1.35rem; font-weight:800; margin-top:2px;">${rcaPct}% <span style="font-size:0.76rem; color:var(--text-muted); font-weight:500;">(${dq.assigned_contacts || 0}/${total})</span></div>
    </div>
    <div class="glass-card" style="padding:13px 16px;">
      <div class="kpi-label">Conformidade Opt-In WA</div>
      <div style="font-size:1.35rem; font-weight:800; margin-top:2px;">${optPct}% <span style="font-size:0.76rem; color:var(--text-muted); font-weight:500;">(${dq.opt_out_contacts || 0} opt-out)</span></div>
    </div>
  `;

  renderSanitizedTable();
  renderRCAsTable();
  renderCentralsTable();
}

function renderSanitizedTable() {
  const q = (document.getElementById('san-search')?.value || '').toLowerCase();
  const cls = document.getElementById('san-cls-filter')?.value || '';
  const valF = document.getElementById('san-valid-filter')?.value || '';

  const filtered = state.contacts.filter(c => {
    if (cls && c.classification !== cls) return false;
    if (valF !== '' && String(c.is_valid) !== valF) return false;
    if (q) {
      const hay = `${c.name} ${c.company_name} ${c.company_cnpj} ${c.phone_e164} ${c.raw_phone} ${c.rca_name}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById('san-count-label').textContent = `${filtered.length} registros`;
  const wrap = document.getElementById('san-records-table');

  if (!filtered.length) {
    wrap.innerHTML = emptyStateHTML('Nenhum registro encontrado', 'Ajuste os filtros ou realize uma nova importação cadastral.');
    return;
  }

  wrap.innerHTML = `
    <div class="table-container">
      <table>
        <thead>
          <tr>
            <th>Empresa / CNPJ</th>
            <th>Contato</th>
            <th>Telefone Original → E.164</th>
            <th>Diagnóstico</th>
            <th>RCA Carteira</th>
            <th>Origem</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          ${filtered.map(c => `
            <tr class="clickable-row" onclick="openContact360(${c.id})">
              <td>
                <strong>${esc(c.company_name || '—')}</strong>
                <div style="font-size:0.74rem; color:var(--text-muted);">${fmtCNPJ(c.company_cnpj)} • ${esc(c.brand)}</div>
              </td>
              <td>
                <strong>${esc(c.name)}</strong>
                <div style="font-size:0.74rem; color:var(--text-muted);">${esc(c.role || c.email || '—')}</div>
              </td>
              <td>
                <span style="color:var(--text-muted); font-size:0.76rem;">${esc(c.raw_phone)}</span><br>
                <strong style="font-family:monospace;">${esc(c.phone_e164 || 'INVÁLIDO')}</strong>
              </td>
              <td>${clsBadge(c.classification)}</td>
              <td>${c.rca_name ? `<span class="badge badge-info">${esc(c.rca_code)}</span> ${esc(c.rca_name)}` : '<span style="color:var(--text-muted);">Sem carteira</span>'}</td>
              <td><span class="badge badge-neutral">${esc(c.phone_source || 'crm')}</span></td>
              <td><button class="btn btn-ghost btn-sm" onclick="event.stopPropagation(); openContact360(${c.id})">360º</button></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>`;
}

function renderRCAsTable() {
  const q = (document.getElementById('rca-search')?.value || '').toLowerCase();
  const list = state.rcas.filter(r => !q || `${r.code} ${r.name} ${r.region} ${r.phones}`.toLowerCase().includes(q));
  const el = document.getElementById('rcas-table-wrap');
  if (!list.length) {
    el.innerHTML = emptyStateHTML('Nenhum RCA cadastrado', 'Cadastre os representantes comerciais para proteger telefones e carteiras.', '+ Cadastrar RCA', "openModal('modal-rca')");
    return;
  }
  el.innerHTML = `
    <div class="table-container">
      <table>
        <thead>
          <tr><th>Código</th><th>Representante</th><th>Região / Praça</th><th>Telefones Monitorados (Anti-Colisão)</th><th>Contatos na Carteira</th><th>Leads</th></tr>
        </thead>
        <tbody>
          ${list.map(r => `
            <tr>
              <td><span class="badge badge-info">${esc(r.code)}</span></td>
              <td><strong>${esc(r.name)}</strong><div style="font-size:0.74rem; color:var(--text-muted);">${esc(r.email || '')}</div></td>
              <td>${esc(r.region || 'Geral')}</td>
              <td style="font-family:monospace; font-size:0.8rem;">${esc(r.phones || '—')}</td>
              <td><strong>${r.contacts_count || 0}</strong></td>
              <td><strong>${r.leads_count || 0}</strong></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>`;
}

function renderCentralsTable() {
  const q = (document.getElementById('central-search')?.value || '').toLowerCase();
  const list = state.centrals.filter(c => !q || `${c.label} ${c.phone_e164} ${c.evidence_source}`.toLowerCase().includes(q));
  const el = document.getElementById('centrals-table-wrap');
  if (!list.length) {
    el.innerHTML = emptyStateHTML('Nenhuma central homologada', 'Registre números de PABX e centrais corporativas verificadas para evitar falsos alertas de duplicidade.');
    return;
  }
  el.innerHTML = `
    <div class="table-container">
      <table>
        <thead>
          <tr><th>Identificação</th><th>Número E.164</th><th>Evidência Comprobatória</th><th>Verificado em</th></tr>
        </thead>
        <tbody>
          ${list.map(c => `
            <tr>
              <td><strong>${esc(c.label)}</strong></td>
              <td style="font-family:monospace;">${esc(c.phone_e164)}</td>
              <td><span class="badge badge-ok">${esc(c.evidence_source)}</span></td>
              <td style="color:var(--text-muted);">${fmtDate(c.verified_at)}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>`;
}

/* CSV Column Mapper */
function splitCSVLine(line, delim) {
  const out = [];
  let cur = '';
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      inQuotes = !inQuotes;
    } else if (ch === delim && !inQuotes) {
      out.push(cur.trim());
      cur = '';
    } else {
      cur += ch;
    }
  }
  out.push(cur.trim());
  return out;
}

function handleCSVFileSelect(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = e => {
    document.getElementById('csv-raw-textarea').value = e.target.result || '';
    parseCSVForMapping();
  };
  reader.readAsText(file, 'UTF-8');
}

function loadSampleCSVForMapper() {
  document.getElementById('csv-raw-textarea').value =
    'razao_social;cnpj_cliente;marca;nome_comprador;cargo;email_contato;telefone_comercial;cod_representante;aceite_whatsapp\n' +
    'Horizonte Materiais Ltda;66.777.888/0001-99;MarcaPiloto;Juliana Martins;Gerente Compras;juliana@horizonte.com.br;(11) 98456-7890;RCA-01;sim\n' +
    'Comercial Atlântico SA;77.888.999/0001-10;MarcaPiloto;Ricardo Tavares;Diretor;ricardo@atlantico.com.br;(11) 98456-7890;RCA-02;nao\n' +
    'Rede Sul Suprimentos;88.999.000/0001-21;MarcaPiloto;Camila Souza;Suprimentos;camila@redesul.com.br;(41) 99234-5678;RCA-03;sim';
  parseCSVForMapping();
}

function parseCSVForMapping() {
  const raw = (document.getElementById('csv-raw-textarea').value || '').trim();
  const ws = document.getElementById('csv-mapper-workspace');
  if (!raw) {
    ws.style.display = 'none';
    return;
  }

  const lines = raw.split(/\r?\n/).filter(l => l.trim().length > 0);
  if (lines.length < 2) {
    ws.style.display = 'none';
    return;
  }

  const delim = (lines[0].split(';').length > lines[0].split(',').length) ? ';' : ',';
  const headers = splitCSVLine(lines[0], delim);
  const rows = lines.slice(1).map(line => {
    const vals = splitCSVLine(line, delim);
    const obj = {};
    headers.forEach((h, idx) => { obj[h] = vals[idx] ?? ''; });
    return obj;
  });

  state.csvHeaders = headers;
  state.csvRows = rows;
  state.csvMapping = {};

  LUX_CSV_FIELDS.forEach(field => {
    const matched = headers.find(h => field.aliases.includes(h.toLowerCase().trim()));
    state.csvMapping[field.key] = matched || '';
  });

  document.getElementById('csv-rows-detected').textContent = `${rows.length} registros detectados`;
  ws.style.display = 'block';
  renderCSVMapperControls();
  renderCSVPreviewTable();
}

function renderCSVMapperControls() {
  const grid = document.getElementById('csv-mapper-grid');
  grid.innerHTML = LUX_CSV_FIELDS.map(f => {
    const opts = `<option value="">-- Ignorar / Padrão --</option>` +
      state.csvHeaders.map(h => `<option value="${esc(h)}" ${state.csvMapping[f.key] === h ? 'selected' : ''}>${esc(h)}</option>`).join('');
    return `
      <div class="mapper-item">
        <div class="field-label" style="margin-bottom:5px;">${esc(f.label)}</div>
        <select style="width:100%;" onchange="updateCSVMapField('${f.key}', this.value)">${opts}</select>
      </div>`;
  }).join('');
}

function updateCSVMapField(fieldKey, csvCol) {
  state.csvMapping[fieldKey] = csvCol;
  renderCSVPreviewTable();
}

function buildMappedContactItems() {
  const m = state.csvMapping;
  return state.csvRows.map(row => {
    const optVal = String(m.opt_in ? row[m.opt_in] : '').trim().toLowerCase();
    return {
      company_name: (m.company_name && row[m.company_name]) ? row[m.company_name] : 'Empresa Importada',
      company_cnpj: (m.company_cnpj && row[m.company_cnpj]) ? row[m.company_cnpj] : null,
      brand: (m.brand && row[m.brand]) ? row[m.brand] : 'MarcaPiloto',
      contact_name: (m.contact_name && row[m.contact_name]) ? row[m.contact_name] : 'Contato Importado',
      role: (m.role && row[m.role]) ? row[m.role] : null,
      email: (m.email && row[m.email]) ? row[m.email] : null,
      phone: (m.phone && row[m.phone]) ? row[m.phone] : '',
      rca_code: (m.rca_code && row[m.rca_code]) ? row[m.rca_code] : null,
      source: 'csv_mapped_import',
      opt_in: ['1', 'true', 'sim', 'yes', 's'].includes(optVal),
      opt_in_source: (m.opt_in_source && row[m.opt_in_source]) ? row[m.opt_in_source] : 'csv_mapped_import',
    };
  }).filter(item => item.phone.trim().length > 0);
}

function renderCSVPreviewTable() {
  const items = buildMappedContactItems().slice(0, 5);
  const el = document.getElementById('csv-preview-table');
  if (!items.length) {
    el.innerHTML = emptyStateHTML('Mapeie a coluna de Telefone', 'Selecione ao menos a coluna correspondente ao Telefone para liberar a importação.');
    return;
  }
  el.innerHTML = `
    <div class="table-container">
      <table>
        <thead>
          <tr><th>Empresa</th><th>CNPJ</th><th>Contato</th><th>Telefone</th><th>Código RCA</th><th>Opt-In</th></tr>
        </thead>
        <tbody>
          ${items.map(it => `
            <tr>
              <td>${esc(it.company_name)}</td>
              <td>${esc(it.company_cnpj || '—')}</td>
              <td>${esc(it.contact_name)}</td>
              <td style="font-family:monospace;">${esc(it.phone)}</td>
              <td>${esc(it.rca_code || '—')}</td>
              <td>${it.opt_in ? '<span class="badge badge-ok">Sim</span>' : '<span class="badge badge-neutral">Não</span>'}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>`;
}

async function executeMappedCSVImport() {
  const items = buildMappedContactItems();
  if (!items.length) {
    showToast('Mapeamento incompleto', 'Associe ao menos a coluna de Telefone antes de importar.', 'warn');
    return;
  }
  try {
    const res = await api('/api/sanitization/ingest', {
      method: 'POST',
      body: JSON.stringify(items),
    });
    const conflicts = res.results.filter(r => r.review_id).length;
    showToast(
      `Importação concluída (${res.processed} registros)`,
      conflicts > 0 ? `${conflicts} caso(s) ambíguo(s) enviados à Fila de Revisão Humana.` : 'Todos os registros validados sem conflitos!'
    );
    document.getElementById('csv-raw-textarea').value = '';
    document.getElementById('csv-mapper-workspace').style.display = 'none';
    await loadAll();
    switchSanSubtab('records', document.querySelector('#mod-sanitization .subtab-btn'));
  } catch (err) {
    showToast('Erro na importação', err.message, 'error');
  }
}

/* =========================================================================
   3. FILA DE REVISÃO (Comparação Visual Lado a Lado)
   ========================================================================= */
async function setReviewStatusFilter(status, btnEl) {
  state.reviewStatusFilter = status;
  document.querySelectorAll('#mod-reviews .subtab-btn').forEach(b => b.classList.remove('active'));
  btnEl.classList.add('active');
  try {
    state.reviews = await api(`/api/reviews?status=${encodeURIComponent(status)}`);
    renderReviewsList();
  } catch (err) {
    showToast('Erro ao filtrar revisões', err.message, 'error');
  }
}

function renderReviewsList() {
  const sev = document.getElementById('rev-severity-filter')?.value || '';
  const typ = document.getElementById('rev-type-filter')?.value || '';
  const q = (document.getElementById('rev-search')?.value || '').toLowerCase();

  const list = state.reviews.filter(r => {
    if (sev && r.severity !== sev) return false;
    if (typ && r.case_type !== typ) return false;
    if (q && !`${r.summary} ${r.case_type} ${r.payload_json} ${r.resolution_note || ''}`.toLowerCase().includes(q)) return false;
    return true;
  });

  document.getElementById('rev-count-badge').textContent = `${list.length} caso(s)`;
  const container = document.getElementById('reviews-comparison-container');

  if (!list.length) {
    container.innerHTML = `<div class="glass-card">${emptyStateHTML('Fila limpa para este filtro', 'Nenhum caso ambíguo ou divergência cadastral encontrada.')}</div>`;
    return;
  }

  container.innerHTML = list.map(r => {
    const sub = r.comparison?.subject || {};
    const right = (r.comparison?.counterparts || [])[0] || null;

    const diffCompany = right && sub.company_name && right.company_name && sub.company_name !== right.company_name;
    const diffCNPJ = right && sub.company_cnpj !== right.company_cnpj;
    const diffRCA = right && (sub.rca_name || '') !== (right.rca_name || '');

    const leftHTML = sub.id ? `
      <div class="kv-list">
        <span class="kv-key">Contato:</span><span class="kv-val">${esc(sub.name)} (#${sub.id})</span>
        <span class="kv-key">Empresa:</span><span class="kv-val ${diffCompany ? 'diff' : ''}">${esc(sub.company_name || '—')}</span>
        <span class="kv-key">CNPJ:</span><span class="kv-val ${diffCNPJ ? 'diff' : ''}">${fmtCNPJ(sub.company_cnpj)}</span>
        <span class="kv-key">Telefone:</span><span class="kv-val" style="font-family:monospace;">${esc(sub.phone_e164 || sub.raw_phone)}</span>
        <span class="kv-key">RCA Atual:</span><span class="kv-val ${diffRCA ? 'diff' : ''}">${esc(sub.rca_name ? `${sub.rca_name} (${sub.rca_code})` : 'Não atribuído')}</span>
        <span class="kv-key">Origem:</span><span class="kv-val">${esc(sub.source || 'import')}</span>
      </div>` : `<div style="color:var(--text-muted); font-size:0.8rem;">Registro bruto sem vínculo ativo.</div>`;

    let rightHTML = '';
    if (right) {
      rightHTML = `
        <div class="kv-list">
          <span class="kv-key">${right.record_type === 'rca' ? 'Entidade:' : 'Contato:'}</span>
          <span class="kv-val">${esc(right.title || `${right.name} (#${right.id})`)}</span>
          <span class="kv-key">Empresa:</span><span class="kv-val ${diffCompany ? 'diff' : ''}">${esc(right.company_name || '—')}</span>
          <span class="kv-key">CNPJ:</span><span class="kv-val ${diffCNPJ ? 'diff' : ''}">${fmtCNPJ(right.company_cnpj)}</span>
          <span class="kv-key">Telefone:</span><span class="kv-val" style="font-family:monospace;">${esc(right.phone_e164 || right.raw_phone)}</span>
          <span class="kv-key">RCA Vínculo:</span><span class="kv-val ${diffRCA ? 'diff' : ''}">${esc(right.rca_name || 'Não atribuído')}</span>
          <span class="kv-key">Praça / Info:</span><span class="kv-val">${esc(right.region || right.source || 'Base Existente')}</span>
        </div>`;
    } else {
      rightHTML = `<div style="color:var(--text-muted); font-size:0.81rem;">Regra determinística acionada por falha sintática/formato E.164 (sem segundo registro conflitante).</div>`;
    }

    const sevBadge = r.severity === 'high'
      ? '<span class="badge badge-danger">Severidade Alta</span>'
      : (r.severity === 'medium' ? '<span class="badge badge-warn">Severidade Média</span>' : '<span class="badge badge-info">Severidade Baixa</span>');

    const footerHTML = r.status === 'pending'
      ? `<div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; padding-top:10px; border-top:1px solid var(--border-subtle);">
           <div style="display:flex; gap:8px; flex-wrap:wrap;">
             <button class="btn btn-primary btn-sm" onclick="openResolveDialog(${r.id}, 'assign_rca')">Atribuir RCA</button>
             <button class="btn btn-secondary btn-sm" onclick="openResolveDialog(${r.id}, 'keep_separate')">Manter Separados</button>
             <button class="btn btn-secondary btn-sm" onclick="openResolveDialog(${r.id}, 'mark_shared_central')">Homologar Central</button>
             <button class="btn btn-ghost btn-sm" onclick="openResolveDialog(${r.id}, 'mark_invalid_phone')">Marcar Inválido</button>
           </div>
           ${sub.id ? `<button class="btn btn-ghost btn-sm" onclick="openContact360(${sub.id})">Inspecionar Contato 360º</button>` : ''}
         </div>`
      : `<div class="callout-success" style="font-size:0.81rem;">
           <strong class="text-success">Resolvido (${esc(r.resolution_action)})</strong> por <strong>${esc(r.resolved_by)}</strong> em ${fmtDate(r.resolved_at)}<br>
           <span style="color:var(--text-secondary);">Justificativa: ${esc(r.resolution_note)}</span>
         </div>`;

    return `
      <div class="review-card severity-${esc(r.severity)}">
        <div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px;">
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            ${sevBadge}
            <span class="badge badge-neutral">${esc(r.case_type)}</span>
            <strong style="font-size:0.95rem;">Caso #${r.id} — ${esc(r.summary)}</strong>
          </div>
          <span style="font-size:0.76rem; color:var(--text-muted);">Detectado em ${fmtDate(r.created_at)}</span>
        </div>

        <div class="comparison-grid">
          <div class="compare-box">
            <div class="compare-box-header">
              <span>Registro Recebido / Sob Análise</span>
              <span class="badge badge-info">Entrada</span>
            </div>
            ${leftHTML}
          </div>
          <div class="compare-vs"><div class="vs-pill">VS</div></div>
          <div class="compare-box">
            <div class="compare-box-header">
              <span>Base Existente / Contraparte</span>
              <span class="badge badge-warn">Conflito</span>
            </div>
            ${rightHTML}
          </div>
        </div>

        ${footerHTML}
      </div>`;
  }).join('');
}

function openResolveDialog(reviewId, defaultAction) {
  openModal('modal-resolve');
  document.getElementById('mres-id').value = reviewId;
  document.getElementById('mres-title').textContent = `Resolver Caso de Revisão #${reviewId}`;
  document.getElementById('mres-action').value = defaultAction;
  document.getElementById('mres-note').value = '';
  toggleResolveRCAField();
}

function toggleResolveRCAField() {
  const act = document.getElementById('mres-action').value;
  document.getElementById('mres-rca-wrap').style.display = act === 'assign_rca' ? 'flex' : 'none';
}

/* =========================================================================
   4. CONTATOS & PROPRIEDADE + VISÃO 360º DRAWER
   ========================================================================= */
function renderContactsModule() {
  const q = (document.getElementById('contacts-search')?.value || '').toLowerCase();
  const ownF = document.getElementById('contacts-owner-filter')?.value || '';
  const waF = document.getElementById('contacts-wa-filter')?.value || '';
  const rcaF = document.getElementById('contacts-rca-select-filter')?.value || '';

  const list = state.contacts.filter(c => {
    if (ownF === 'assigned' && !c.owner_rca_id) return false;
    if (ownF === 'unassigned' && c.owner_rca_id) return false;
    if (waF === 'opt_in' && (!c.opt_in || c.opt_out)) return false;
    if (waF === 'no_opt_in' && (c.opt_in || c.opt_out)) return false;
    if (waF === 'opt_out' && !c.opt_out) return false;
    if (rcaF && String(c.owner_rca_id) !== String(rcaF)) return false;
    if (q && !`${c.name} ${c.email} ${c.company_name} ${c.company_cnpj} ${c.phone_e164} ${c.raw_phone}`.toLowerCase().includes(q)) return false;
    return true;
  });

  document.getElementById('contacts-total-pill').textContent = `${list.length} contato(s)`;
  const el = document.getElementById('contacts-table-container');

  if (!list.length) {
    el.innerHTML = emptyStateHTML('Nenhum contato corresponde aos filtros', 'Limpe os filtros ou cadastre novos contatos.');
    return;
  }

  el.innerHTML = `
    <div class="table-container">
      <table>
        <thead>
          <tr>
            <th>Contato</th>
            <th>Vínculo Empresarial</th>
            <th>Canal Normalizado</th>
            <th>Proprietário (Carteira RCA)</th>
            <th>WhatsApp Compliance</th>
            <th>Ações</th>
          </tr>
        </thead>
        <tbody>
          ${list.map(c => {
            const waBadge = c.opt_out
              ? '<span class="badge badge-danger">Opt-Out Bloqueado</span>'
              : (c.opt_in ? '<span class="badge badge-ok">Opt-In Verificado</span>' : '<span class="badge badge-warn">Pendente Opt-In</span>');
            return `
              <tr class="clickable-row" onclick="openContact360(${c.id})">
                <td>
                  <div style="display:flex; align-items:center; gap:10px;">
                    <div class="avatar-circle" style="width:34px;height:34px;min-width:34px;font-size:0.8rem;border-radius:9px;">${esc(initials(c.name))}</div>
                    <div>
                      <strong>${esc(c.name)}</strong>
                      <div style="font-size:0.74rem; color:var(--text-muted);">${esc(c.role || c.email || 'Contato Comercial')}</div>
                    </div>
                  </div>
                </td>
                <td>
                  <strong>${esc(c.company_name || '—')}</strong>
                  <div style="font-size:0.74rem; color:var(--text-muted);">${fmtCNPJ(c.company_cnpj)}</div>
                </td>
                <td>
                  <div style="font-family:monospace; font-weight:600;">${esc(c.phone_e164 || c.raw_phone)}</div>
                  <div style="margin-top:2px;">${clsBadge(c.classification)}</div>
                </td>
                <td>
                  ${c.rca_name
                    ? `<strong>${esc(c.rca_name)}</strong><div style="font-size:0.74rem; color:var(--accent-bright);">${esc(c.rca_code)} • ${esc(c.rca_region || 'Geral')}</div>`
                    : '<span class="badge badge-neutral">Carteira Livre</span>'}
                </td>
                <td>${waBadge}</td>
                <td onclick="event.stopPropagation()">
                  <div style="display:flex; gap:6px;">
                    <button class="btn btn-secondary btn-sm" onclick="openContact360(${c.id})">Visão 360º</button>
                    <button class="btn btn-ghost btn-sm" onclick="openTransferRCAModal(${c.id}, ${c.owner_rca_id || 'null'})">Carteira</button>
                  </div>
                </td>
              </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>`;
}

async function openContact360(contactId) {
  const drawer = document.getElementById('drawer-360');
  const body = document.getElementById('d360-body');
  drawer.classList.add('open');
  body.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div>';

  try {
    const data = await api(`/api/contacts/${contactId}/360`);
    const c = data.contact;
    document.getElementById('d360-avatar').textContent = initials(c.name);
    document.getElementById('d360-name').textContent = c.name;
    document.getElementById('d360-sub').textContent = `${c.role || 'Contato'} • ${c.company_name || 'Sem empresa'} • ID #${c.id}`;

    const waPill = c.opt_out
      ? '<span class="badge badge-danger">Opt-Out Ativo (Envios Bloqueados)</span>'
      : (c.opt_in ? '<span class="badge badge-ok">Opt-In Ativo</span>' : '<span class="badge badge-warn">Sem Opt-In</span>');

    // Merge unified chronological timeline
    const events = [];
    (data.ownership_history || []).forEach(h => {
      events.push({
        ts: h.created_at,
        badge: '<span class="badge badge-purple">Carteira RCA</span>',
        title: `Propriedade: ${h.previous_rca_name || 'Livre'} → ${h.new_rca_name || 'Livre'}`,
        desc: `Decisor: ${h.decided_by} • Motivo: ${h.reason}`,
      });
    });
    (data.evidences || []).forEach(ev => {
      events.push({
        ts: ev.verified_at || ev.created_at,
        badge: '<span class="badge badge-info">Evidência</span>',
        title: `Verificação (${ev.evidence_type}) via ${ev.source}`,
        desc: ev.payload_json,
      });
    });
    (data.leads || []).forEach(l => {
      events.push({
        ts: l.created_at,
        badge: '<span class="badge badge-ok">Oportunidade SDR</span>',
        title: `Lead #${l.id} (${l.brand}) — Score ${l.qualification_score}`,
        desc: `${l.status} • ${l.qualification_notes || ''}`,
      });
    });
    (data.whatsapp_messages || []).forEach(m => {
      events.push({
        ts: m.created_at,
        badge: `<span class="badge ${m.direction === 'inbound' ? 'badge-neutral' : 'badge-info'}">WhatsApp ${m.direction === 'inbound' ? 'Recebido' : 'Enviado'}</span>`,
        title: m.body,
        desc: m.direction === 'outbound' ? `Categoria: ${m.category} • Tarifa: ${fmtBRL(m.cost_brl)}` : 'Mensagem do cliente',
      });
    });
    events.sort((a, b) => String(b.ts).localeCompare(String(a.ts)));

    body.innerHTML = `
      <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between;">
        <div style="display:flex; gap:6px; flex-wrap:wrap;">
          ${clsBadge(c.classification)}
          ${waPill}
        </div>
        <div style="display:flex; gap:6px;">
          ${(!c.opt_in || c.opt_out)
            ? `<button class="btn btn-success btn-sm" onclick="toggleContactOptIn(${c.id}, true)">Registrar Opt-In</button>`
            : ''}
          ${!c.opt_out
            ? `<button class="btn btn-danger btn-sm" onclick="triggerOptOut360(${c.id})">Bloquear Opt-Out</button>`
            : ''}
        </div>
      </div>

      <div class="grid-2" style="margin-bottom:0;">
        <div class="inspector-section">
          <h4>Vínculo Empresarial</h4>
          <div style="font-weight:700; font-size:0.94rem;">${esc(c.company_name || '—')}</div>
          <div style="font-size:0.79rem; color:var(--text-muted); margin-top:2px;">CNPJ: ${fmtCNPJ(c.company_cnpj)} • Marca: ${esc(c.brand)}</div>
          <div style="font-size:0.8rem; margin-top:8px;">Tel: <strong style="font-family:monospace;">${esc(c.phone_e164 || c.raw_phone)}</strong></div>
          <div style="font-size:0.79rem; color:var(--text-secondary);">E-mail: ${esc(c.email || '—')}</div>
        </div>

        <div class="inspector-section">
          <h4>Carteira &amp; Propriedade</h4>
          <div style="font-weight:700; font-size:0.94rem;">${esc(c.rca_name ? `${c.rca_name} (${c.rca_code})` : 'Sem RCA Atribuído')}</div>
          <div style="font-size:0.79rem; color:var(--text-muted); margin-top:2px;">Praça: ${esc(c.rca_region || '—')}</div>
          <div style="margin-top:10px;">
            <button class="btn btn-primary btn-sm" onclick="openTransferRCAModal(${c.id}, ${c.rca_id || 'null'})">Transferir / Alterar RCA</button>
          </div>
        </div>
      </div>

      ${data.company_peers.length ? `
        <div class="inspector-section">
          <h4>Outros Contatos na Mesma Empresa (${data.company_peers.length})</h4>
          <div style="display:flex; flex-direction:column; gap:6px;">
            ${data.company_peers.map(p => `
              <div class="peer-row">
                <div><strong>${esc(p.name)}</strong> <span style="color:var(--text-muted);">(${esc(p.phone_e164 || p.raw_phone)})</span></div>
                <button class="btn btn-ghost btn-sm" onclick="openContact360(${p.id})">Abrir</button>
              </div>
            `).join('')}
          </div>
        </div>` : ''}

      <div>
        <h3 style="margin:0 0 12px; font-size:0.92rem;">Linha do Tempo de Relacionamento &amp; Auditoria (${events.length})</h3>
        ${events.length ? `
          <div class="timeline">
            ${events.map(e => `
              <div class="timeline-item">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:4px;">
                  ${e.badge}
                  <span style="font-size:0.72rem; color:var(--text-muted);">${fmtDate(e.ts)}</span>
                </div>
                <div style="font-weight:600; font-size:0.83rem;">${esc(e.title)}</div>
                <div style="font-size:0.76rem; color:var(--text-muted); margin-top:2px; word-break:break-word;">${esc(e.desc)}</div>
              </div>
            `).join('')}
          </div>` : emptyStateHTML('Sem eventos registrados', 'Nenhuma interação encontrada.')}
      </div>
    `;
  } catch (err) {
    body.innerHTML = emptyStateHTML('Falha ao carregar Visão 360º', err.message);
  }
}

function openTransferRCAModal(contactId, currentRcaId) {
  openModal('modal-transfer-rca');
  document.getElementById('mtr-contact-id').value = contactId;
  document.getElementById('mtr-rca-id').value = currentRcaId ? String(currentRcaId) : '';
  document.getElementById('mtr-reason').value = '';
}

async function toggleContactOptIn(contactId, optIn) {
  try {
    await api(`/api/contacts/${contactId}/opt-in`, {
      method: 'POST',
      body: JSON.stringify({ opt_in: optIn, source: 'visao_360_operador', actor: 'operador_governanca' }),
    });
    showToast('Opt-In atualizado', 'Autorização WhatsApp registrada com sucesso.');
    await loadAll();
    openContact360(contactId);
  } catch (err) {
    showToast('Erro ao atualizar Opt-In', err.message, 'error');
  }
}

async function triggerOptOut360(contactId) {
  try {
    await api('/api/whatsapp/opt-out', {
      method: 'POST',
      body: JSON.stringify({ contact_id: contactId, reason: 'opt_out_visao_360' }),
    });
    showToast('Opt-Out ativado', 'Contato bloqueado imediatamente para disparos WhatsApp.', 'warn');
    await loadAll();
    openContact360(contactId);
  } catch (err) {
    showToast('Erro ao registrar Opt-Out', err.message, 'error');
  }
}

/* =========================================================================
   5. SDR, WHATSAPP & VENDAS (Central de Conversas + 3 Papéis)
   ========================================================================= */
function switchSDRSubtab(sub, btnEl) {
  document.querySelectorAll('#mod-sdr .subtab-btn').forEach(b => b.classList.remove('active'));
  btnEl.classList.add('active');
  document.getElementById('sdr-sub-inbox').style.display = sub === 'inbox' ? 'block' : 'none';
  document.getElementById('sdr-sub-sales').style.display = sub === 'sales' ? 'block' : 'none';
  const finEl = document.getElementById('sdr-sub-finops');
  if (finEl) finEl.style.display = sub === 'finops' ? 'block' : 'none';
}

function openLeadInSDR(leadId) {
  state.selectedLeadId = leadId;
  navigateTo('sdr');
  selectSDRLead(leadId);
}

async function renderSDRModule() {
  renderSDRLeadList();
  await renderActiveLeadWorkspace();
  renderSalesSubtab();
  renderFinOpsSubtab();
}

function renderSDRLeadList() {
  const q = (document.getElementById('sdr-lead-search')?.value || '').toLowerCase();
  const st = document.getElementById('sdr-status-filter')?.value || '';

  const filtered = state.leads.filter(l => {
    if (st === 'handoff' && !['exception_human_handoff', 'in_human_attendance'].includes(l.status)) return false;
    if (st && st !== 'handoff' && l.status !== st) return false;
    if (q && !`${l.raw_name} ${l.phone_e164} ${l.raw_phone} ${l.brand} ${l.company_name}`.toLowerCase().includes(q)) return false;
    return true;
  });

  document.getElementById('sdr-queue-count').textContent = filtered.length;
  const listEl = document.getElementById('sdr-lead-list');

  if (!filtered.length) {
    listEl.innerHTML = emptyStateHTML('Fila vazia', 'Nenhuma oportunidade neste filtro.');
    return;
  }

  listEl.innerHTML = filtered.map(l => `
    <div class="lead-thread-item ${l.id === state.selectedLeadId ? 'active' : ''}" onclick="selectSDRLead(${l.id})">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:4px;">
        <strong style="font-size:0.86rem;">#${l.id} ${esc(l.raw_name)}</strong>
        <span class="badge ${l.qualification_score >= 60 ? 'badge-ok' : 'badge-neutral'}">${l.qualification_score} pts</span>
      </div>
      <div style="font-size:0.75rem; color:var(--text-muted); margin-bottom:6px;">
        ${esc(l.phone_e164 || l.raw_phone)} • ${esc(l.brand)}
      </div>
      <div style="display:flex; justify-content:space-between; align-items:center;">
        ${leadStatusBadge(l.status)}
        <span style="font-size:0.71rem; color:var(--text-muted);">${l.message_count || 0} msg</span>
      </div>
    </div>
  `).join('');
}

async function selectSDRLead(leadId) {
  state.selectedLeadId = leadId;
  renderSDRLeadList();
  await renderActiveLeadWorkspace();
}

async function renderActiveLeadWorkspace() {
  const chatPanel = document.getElementById('sdr-chat-panel');
  const inspPanel = document.getElementById('sdr-inspector-panel');
  const lead = state.leads.find(l => l.id === state.selectedLeadId);

  if (!lead) {
    chatPanel.innerHTML = emptyStateHTML('Selecione ou simule um Lead', 'Escolha uma oportunidade à esquerda para abrir a Central de Conversas WhatsApp.', '+ Simular Lead', "openModal('modal-lead')");
    inspPanel.innerHTML = emptyStateHTML('Inspetor Comercial', 'Os dados de qualificação, transbordo humano e comissão aparecerão aqui.');
    return;
  }

  try {
    const [msgs, dossier] = await Promise.all([
      api(`/api/whatsapp/messages?lead_id=${lead.id}`),
      api(`/api/sdr/leads/${lead.id}/dossier`).catch(() => null),
    ]);
    state.leadMessages = msgs;
    state.activeDossier = dossier;
  } catch {
    state.leadMessages = [];
    state.activeDossier = null;
  }

  const tplCatalog = state.finops?.templates || [];
  const tplMap = {};
  tplCatalog.forEach(t => { tplMap[t.name] = t; });

  const optStatusBadge = lead.contact_opt_out
    ? '<span class="badge badge-danger">Opt-Out Bloqueado</span>'
    : (lead.contact_opt_in ? '<span class="badge badge-ok">Opt-In Ativo</span>' : '<span class="badge badge-warn">Sem Opt-In</span>');

  const slaBadge = lead.sla_breached
    ? '<span class="badge badge-warn">Resgate SLA Central (60/40)</span>'
    : (lead.owner_rca_id ? '<span class="badge badge-info">SLA RCA: Dentro da Janela</span>' : '');

  const bubbles = state.leadMessages.length
    ? state.leadMessages.map(m => {
        const tplInfo = m.template_name ? tplMap[m.template_name] : null;
        const qrButtons = (m.direction === 'outbound' && tplInfo && tplInfo.quick_replies?.length)
          ? `<div class="quick-replies-row">` +
            tplInfo.quick_replies.map(qr => `<button type="button" class="qr-pill" onclick="simulateQuickReplyClick(${lead.id}, '${esc(qr)}')" title="Simular clique do cliente neste botão interativo">↩ ${esc(qr)}</button>`).join('') +
            `</div>`
          : '';
        return `
          <div class="chat-bubble ${m.direction === 'inbound' ? 'inbound' : 'outbound'}">
            <div>${esc(m.body)}</div>
            ${qrButtons}
            <div class="chat-bubble-meta">
              <span>${fmtDate(m.created_at)}</span>
              ${m.direction === 'outbound' ? `
                <span>• ${esc(m.category)}</span>
                ${m.template_name ? `<span>• tpl:${esc(m.template_name)}</span>` : ''}
                <span>• ${m.within_24h_window ? 'Janela 24h' : 'Fora 24h'}</span>
                <span class="badge badge-ok" style="padding:0 6px; font-size:0.68rem;">${fmtBRL(m.cost_brl)}</span>
              ` : '<span>• Cliente</span>'}
            </div>
          </div>
        `;
      }).join('')
    : `<div class="chat-system-pill">Nenhuma mensagem trocada ainda neste atendimento.</div>`;

  const handoffBanner = lead.status === 'exception_human_handoff'
    ? `<div class="chat-system-pill pill-danger">
         Transbordo Humano Acionado (${esc(lead.exception_reason || 'Exceção')}) — Aguardando operador assumir
       </div>`
    : (lead.status === 'in_human_attendance'
      ? `<div class="chat-system-pill pill-warn">
           Atendimento humano em andamento por ${esc(lead.sdr_assignee)}${lead.sla_breached ? ' (Resgate SLA — Carteira RCA Preservada)' : ''}
         </div>` : '');

  const tplOptionsHTML = `<option value="">Sem Template (Livre na janela 24h)</option>` +
    (tplCatalog.length
      ? tplCatalog.map(t => `<option value="${esc(t.name)}">Template: ${esc(t.name)} (${esc(t.category)} • ${fmtBRL(t.unit_cost_brl)})</option>`).join('')
      : `<option value="boas_vindas_sdr_v1">Template: boas_vindas_sdr_v1</option><option value="qualificacao_marca_v1">Template: qualificacao_marca_v1</option><option value="retorno_atendimento_v1">Template: retorno_atendimento_v1</option>`);

  chatPanel.innerHTML = `
    <div class="col-header" style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
      <div>
        <strong style="font-size:0.93rem;">${esc(lead.raw_name)}</strong>
        <span style="font-family:monospace; font-size:0.78rem; color:var(--text-muted); margin-left:6px;">${esc(lead.phone_e164 || lead.raw_phone)}</span>
        <div style="font-size:0.74rem; color:var(--text-muted);">Marca: ${esc(lead.brand)} • Origem: ${esc(lead.source)} • Custo acumulado: <strong>${fmtBRL(lead.total_wa_cost_brl)}</strong></div>
      </div>
      <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
        ${slaBadge}
        ${optStatusBadge}
        <button class="btn btn-ghost btn-sm" onclick="promptInboundReply(${lead.id})">Simular Mensagem Cliente</button>
      </div>
    </div>

    <div class="chat-messages" id="chat-scroll-box">
      <div class="chat-system-pill">Lead #${lead.id} recebido de forma idempotente • Score IA: ${lead.qualification_score}/100</div>
      ${bubbles}
      ${handoffBanner}
    </div>

    <form class="chat-composer" onsubmit="sendChatWhatsApp(event, ${lead.id})">
      <div class="composer-controls">
        <select id="chat-wa-cat" onchange="updateComposerCostPreview()">
          <option value="SERVICE">SERVICE (R$ 0,16)</option>
          <option value="UTILITY">UTILITY (R$ 0,05)</option>
          <option value="MARKETING">MARKETING (R$ 0,34)</option>
          <option value="AUTHENTICATION">AUTHENTICATION (R$ 0,18)</option>
        </select>
        <select id="chat-wa-tpl" onchange="handleComposerTemplateChange()">
          ${tplOptionsHTML}
        </select>
        <label class="checkbox-row" style="font-size:0.76rem;">
          <input type="checkbox" id="chat-wa-24h" checked onchange="updateComposerCostPreview()" />
          <span>Janela 24h ativa</span>
        </label>
        <span id="chat-cost-preview" class="badge badge-info" style="margin-left:auto;">Tarifa vigente: R$ 0,16</span>
      </div>
      <div class="composer-input-row">
        <input id="chat-wa-body" required placeholder="Digite a mensagem oficial WhatsApp Business..." />
        <button type="submit" class="btn btn-primary">Enviar Oficial</button>
      </div>
    </form>
  `;

  const scrollBox = document.getElementById('chat-scroll-box');
  if (scrollBox) scrollBox.scrollTop = scrollBox.scrollHeight;

  const leadSale = state.sales.find(s => s.lead_id === lead.id);
  const d = state.activeDossier;

  const dossierHTML = d ? `
    <div class="dossier-card">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:6px;">
        <strong style="font-size:0.78rem; text-transform:uppercase; letter-spacing:0.04em; color:var(--accent-bright);">Dossiê de Passagem de Bastão</strong>
        <button class="btn btn-ghost btn-sm" style="padding:2px 8px; font-size:0.71rem;" onclick="copyLeadDossier()">Copiar</button>
      </div>
      <div class="dossier-grid">
        <div class="dossier-chip">
          <div class="dossier-chip-lbl">Intenção Extraída</div>
          <div class="dossier-chip-val">${esc(d.extracted_context.intent)}</div>
        </div>
        <div class="dossier-chip">
          <div class="dossier-chip-lbl">Volume / Escopo</div>
          <div class="dossier-chip-val">${esc(d.extracted_context.volume)}</div>
        </div>
        <div class="dossier-chip">
          <div class="dossier-chip-lbl">Urgência</div>
          <div class="dossier-chip-val">${esc(d.extracted_context.urgency)}</div>
        </div>
        <div class="dossier-chip">
          <div class="dossier-chip-lbl">Score IA</div>
          <div class="dossier-chip-val">${d.qualification_score}/100</div>
        </div>
      </div>
      <div style="font-size:0.75rem; color:var(--text-secondary); margin-top:6px;">
        <strong>Lastro Carteira:</strong> ${esc(d.wallet_governance.rca_label)}<br>
        <span class="text-muted">${esc(d.wallet_governance.ownership_proof)}</span>
      </div>
      <div style="font-size:0.75rem; margin-top:6px; padding-top:6px; border-top:1px solid var(--border-subtle);">
        <strong>Próxima Ação:</strong> <span style="color:var(--text-secondary);">${esc(d.recommended_next_step)}</span>
      </div>
    </div>
  ` : '';

  inspPanel.innerHTML = `
    <div class="col-header">
      <strong style="font-size:0.88rem;">Inspetor de Governança &amp; Conversão</strong>
    </div>
    <div class="inspector-body">
      ${dossierHTML}

      <div class="inspector-section">
        <h4>SLA "Anti-Lead Esquecido" &amp; Carteira</h4>
        <div style="font-size:0.79rem; margin-bottom:8px;">
          RCA Proprietário: <strong>${esc(lead.rca_name ? `${lead.rca_name} (${lead.rca_code})` : 'Não vinculado')}</strong>
        </div>
        ${lead.sla_breached ? `
          <div class="badge badge-warn" style="margin-bottom:8px;">SLA Expirado • Resgatado por ${esc(lead.sla_rescued_by || 'Central')}</div>
          <div style="font-size:0.74rem; color:var(--text-muted);">Carteira RCA mantida intacta. Split automático 60% RCA / 40% Central habilitado na conversão.</div>
        ` : (lead.status !== 'converted' ? `
          <div style="font-size:0.74rem; color:var(--text-muted); margin-bottom:8px;">Se o RCA não assumir no prazo, a Central resgata o atendimento sem apagar a carteira original.</div>
          ${state.rbacRole !== 'rca' ? `<button class="btn btn-secondary btn-sm" style="width:100%;" onclick="triggerSLABreachRescue(${lead.id})">Simular Estouro de SLA (Resgate Central)</button>` : ''}
        ` : `<span class="badge badge-ok">SLA Cumprido • Venda Concluída</span>`)}
        ${lead.contact_id ? `<button class="btn btn-ghost btn-sm" style="margin-top:8px; width:100%;" onclick="openContact360(${lead.contact_id})">Abrir Visão 360º do Contato</button>` : ''}
      </div>

      <div class="inspector-section">
        <h4>Controle de Transbordo Humano</h4>
        <div style="font-size:0.79rem; margin-bottom:10px;">
          Operador Atual: <strong>${esc(lead.sdr_assignee || 'sdr_ai_pilot')}</strong>
          ${lead.exception_reason ? `<div class="text-danger" style="font-size:0.75rem; margin-top:3px; font-weight:600;">Motivo: ${esc(lead.exception_reason)}</div>` : ''}
        </div>
        <div style="display:flex; flex-direction:column; gap:6px;">
          ${lead.status !== 'in_human_attendance' ? `
            <button class="btn btn-secondary btn-sm" onclick="triggerLeadHandoff(${lead.id}, 'claim_by_operator')">Assumir Atendimento Humano</button>
          ` : ''}
          ${lead.status !== 'exception_human_handoff' ? `
            <button class="btn btn-danger btn-sm" onclick="triggerLeadHandoff(${lead.id}, 'escalate_to_human')">Escalar para Fila Humana</button>
          ` : ''}
          ${['exception_human_handoff', 'in_human_attendance'].includes(lead.status) ? `
            <button class="btn btn-ghost btn-sm" onclick="triggerLeadHandoff(${lead.id}, 'return_to_sdr')">Devolver ao SDR IA</button>
          ` : ''}
        </div>
      </div>

      <div class="inspector-section">
        <h4>Conversão &amp; Comissão (3 Papéis)</h4>
        ${leadSale ? `
          <div class="callout-success" style="padding:9px 11px; font-size:0.8rem;">
            <strong class="text-success">Venda #${leadSale.id} Convertida: ${fmtBRL(leadSale.amount_brl)}</strong><br>
            <span>Comissão Total: <strong>${fmtBRL(leadSale.commission_brl)}</strong> (${Math.round(leadSale.commission_rate * 100)}%)</span><br>
            <span style="font-size:0.74rem; color:var(--text-secondary);">
              ${leadSale.split_mode === 'sla_shared_split'
                ? `Split SLA: RCA ${fmtBRL(leadSale.rca_commission_brl)} / Central ${fmtBRL(leadSale.central_commission_brl)}`
                : `100% Carteira RCA: ${fmtBRL(leadSale.rca_commission_brl || leadSale.commission_brl)}`}
            </span>
          </div>
        ` : `
          <p style="margin:0 0 10px; font-size:0.78rem; color:var(--text-muted);">Preserve o RCA da carteira original mesmo quando o fechamento ocorrer pelo atendimento central.</p>
          <button class="btn btn-success btn-sm" style="width:100%;" onclick="openSaleModalForLead(${lead.id})">Converter &amp; Atribuir Venda</button>
        `}
      </div>
    </div>
  `;
}

function updateComposerCostPreview() {
  const cat = document.getElementById('chat-wa-cat')?.value || 'SERVICE';
  const w24 = document.getElementById('chat-wa-24h')?.checked;
  const tpl = document.getElementById('chat-wa-tpl')?.value;
  const cost = WA_PRICING_BR[cat] || 0.16;
  const badge = document.getElementById('chat-cost-preview');
  if (!badge) return;

  if ((!w24 || cat === 'MARKETING') && !tpl) {
    badge.className = 'badge badge-warn';
    badge.textContent = `Requer Template • ${fmtBRL(cost)}`;
  } else {
    badge.className = 'badge badge-info';
    badge.textContent = `Tarifa vigente: ${fmtBRL(cost)}`;
  }
}

async function sendChatWhatsApp(e, leadId) {
  e.preventDefault();
  const body = document.getElementById('chat-wa-body').value;
  const category = document.getElementById('chat-wa-cat').value;
  const template_name = document.getElementById('chat-wa-tpl').value || null;
  const within_24h_window = document.getElementById('chat-wa-24h').checked;

  try {
    const res = await api('/api/whatsapp/send', {
      method: 'POST',
      body: JSON.stringify({ lead_id: leadId, category, market: 'BR', template_name, body, within_24h_window }),
    });
    showToast('WhatsApp enviado', `Categoria ${res.category} • Custo contabilizado: ${fmtBRL(res.cost_brl)}`);
    await loadAll();
  } catch (err) {
    showToast('Bloqueio de Compliance WhatsApp', err.message, 'error');
  }
}

async function promptInboundReply(leadId) {
  const msg = window.prompt(
    'Simular mensagem recebida do cliente no WhatsApp:\n(Dica: teste "quero orçamento", "falar com atendente humano" ou "SAIR")',
    'Quero confirmar o pedido e prazo de entrega'
  );
  if (!msg || !msg.trim()) return;
  try {
    const res = await api('/api/whatsapp/inbound', {
      method: 'POST',
      body: JSON.stringify({ lead_id: leadId, body: msg }),
    });
    if (res.opted_out) {
      showToast('Opt-Out automático acionado', 'O cliente enviou palavra-chave de bloqueio.', 'warn');
    } else if (res.status === 'exception_human_handoff') {
      showToast('Transbordo humano detectado', 'O lead foi movido para a fila de exceção humana.', 'warn');
    } else {
      showToast('Mensagem recebida', `Score atualizado: ${res.qualification_score} pts`);
    }
    await loadAll();
  } catch (err) {
    showToast('Erro ao simular mensagem', err.message, 'error');
  }
}

async function triggerLeadHandoff(leadId, action) {
  try {
    await api(`/api/sdr/leads/${leadId}/handoff`, {
      method: 'POST',
      body: JSON.stringify({
        action,
        operator: 'operador_central_01',
        note: `Ação manual via Central de Conversas (${action})`,
      }),
    });
    showToast('Atendimento atualizado', 'Transição de atendimento registrada na auditoria.');
    await loadAll();
  } catch (err) {
    showToast('Erro no transbordo', err.message, 'error');
  }
}

function openSaleModalForLead(leadId) {
  openModal('modal-sale');
  document.getElementById('msale-lead-id').value = String(leadId);
  syncSaleDefaultRCA();
}

function handleComposerTemplateChange() {
  const tplName = document.getElementById('chat-wa-tpl')?.value;
  if (tplName && state.finops?.templates) {
    const found = state.finops.templates.find(t => t.name === tplName);
    if (found) {
      document.getElementById('chat-wa-cat').value = found.category;
      const bodyInput = document.getElementById('chat-wa-body');
      if (bodyInput && !bodyInput.value.trim()) {
        const lead = state.leads.find(l => l.id === state.selectedLeadId);
        bodyInput.value = found.body_text
          .replace('{{1}}', lead?.raw_name || 'Cliente')
          .replace('{{2}}', lead?.brand || 'MarcaPiloto');
      }
    }
  }
  updateComposerCostPreview();
}

async function simulateQuickReplyClick(leadId, replyText) {
  try {
    const res = await api('/api/whatsapp/inbound', {
      method: 'POST',
      body: JSON.stringify({ lead_id: leadId, body: replyText }),
    });
    showToast('Botão interativo clicado pelo cliente', `Resposta "${replyText}" processada • Score: ${res.qualification_score} pts`);
    await loadAll();
  } catch (err) {
    showToast('Erro ao processar botão', err.message, 'error');
  }
}

function copyLeadDossier() {
  const txt = state.activeDossier?.summary_text;
  if (!txt) return;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(txt).then(() => {
      showToast('Dossiê copiado', 'Resumo executivo pronto para colar no WhatsApp ou CRM.');
    });
  } else {
    showToast('Dossiê gerado', txt);
  }
}

async function triggerSLABreachRescue(leadId) {
  try {
    await api(`/api/sdr/leads/${leadId}/sla-breach`, {
      method: 'POST',
      body: JSON.stringify({
        rescued_by: 'central_resgate_sla',
        reason: 'Janela SLA de 2h do RCA expirada sem primeiro atendimento',
      }),
    });
    showToast(
      'Resgate SLA Ativado!',
      'Atendimento assumido pela Central preservando a carteira original do RCA (Split 60/40 habilitado).',
      'warn'
    );
    await loadAll();
  } catch (err) {
    showToast('Bloqueio / Erro SLA', err.message, 'error');
  }
}

function syncSaleDefaultRCA() {
  const leadId = Number(document.getElementById('msale-lead-id')?.value);
  const lead = state.leads.find(l => l.id === leadId);
  if (lead) {
    document.getElementById('msale-rca-id').value = lead.owner_rca_id ? String(lead.owner_rca_id) : '';
    document.getElementById('msale-opp-owner').value = lead.sdr_assignee || 'sdr_ai_pilot';
    const splitSel = document.getElementById('msale-split-mode');
    if (splitSel) {
      splitSel.value = lead.sla_breached ? 'sla_shared_split' : 'auto';
    }
    updateSaleCommissionPreview();
  }
}

function updateSaleCommissionPreview() {
  const amt = Number(document.getElementById('msale-amount')?.value || 0);
  const pct = Number(document.getElementById('msale-rate-pct')?.value || 0);
  const comm = amt * (pct / 100);
  const el = document.getElementById('msale-preview');
  if (el) el.textContent = fmtBRL(comm);

  const leadId = Number(document.getElementById('msale-lead-id')?.value);
  const lead = state.leads.find(l => l.id === leadId);
  const modeSel = document.getElementById('msale-split-mode')?.value || 'auto';
  const sharePct = Number(document.getElementById('msale-rca-share')?.value || 60);
  const effectiveSplit = modeSel === 'auto'
    ? (lead?.sla_breached ? 'sla_shared_split' : 'standard_100_rca')
    : modeSel;

  const detailEl = document.getElementById('msale-split-detail');
  if (detailEl) {
    if (effectiveSplit === 'sla_shared_split') {
      const rcaVal = comm * (sharePct / 100);
      const cenVal = comm - rcaVal;
      detailEl.textContent = `Split SLA (${sharePct}% / ${100 - sharePct}%): Carteira RCA ${fmtBRL(rcaVal)} + Resgate Central ${fmtBRL(cenVal)}`;
    } else {
      detailEl.textContent = `100% Carteira RCA Original (${fmtBRL(comm)})`;
    }
  }
}

function renderSalesSubtab() {
  const m = state.metrics || {};
  const avgTicket = state.sales.length ? m.sales_total_brl / state.sales.length : 0;

  document.getElementById('sales-kpis').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Faturamento Atribuído</div>
      <div class="kpi-value">${fmtBRL(m.sales_total_brl)}</div>
      <div class="kpi-foot"><span class="trend-chip up">${state.sales.length} vendas convertidas</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Comissões Apuradas</div>
      <div class="kpi-value">${fmtBRL(m.commissions_total_brl)}</div>
      <div class="kpi-foot"><span class="trend-chip info">Regras auditadas em 3 papéis + SLA</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Ticket Médio</div>
      <div class="kpi-value">${fmtBRL(avgTicket)}</div>
      <div class="kpi-foot"><span class="trend-chip up">Investimento WA: ${fmtBRL(m.whatsapp_cost_brl)}</span></div>
    </div>
  `;

  const el = document.getElementById('sales-table-container');
  if (!state.sales.length) {
    el.innerHTML = emptyStateHTML('Nenhuma venda registrada', 'Converta oportunidades qualificadas preservando os 3 papéis comerciais.');
    return;
  }

  el.innerHTML = `
    <div class="table-container">
      <table>
        <thead>
          <tr>
            <th>Venda / Data</th>
            <th>Lead / Empresa</th>
            <th>1. Proprietário Carteira (RCA)</th>
            <th>2. Resp. Oportunidade (SDR)</th>
            <th>3. Resp. Venda (Fechamento)</th>
            <th>Valor Venda</th>
            <th>Política Split</th>
            <th>Comissão Auditada</th>
          </tr>
        </thead>
        <tbody>
          ${state.sales.map(s => `
            <tr>
              <td><strong>#${s.id}</strong><div style="font-size:0.73rem; color:var(--text-muted);">${fmtDate(s.created_at)}</div></td>
              <td><strong>${esc(s.lead_name || `Lead #${s.lead_id}`)}</strong><div style="font-size:0.73rem; color:var(--text-muted);">${esc(s.company_name || '')}</div></td>
              <td>${s.relationship_rca_name ? `<span class="badge badge-info">${esc(s.relationship_rca_code)}</span> ${esc(s.relationship_rca_name)}` : '—'}</td>
              <td><span class="badge badge-neutral">${esc(s.opportunity_owner)}</span></td>
              <td><span class="badge badge-purple">${esc(s.sale_owner)}</span></td>
              <td><strong>${fmtBRL(s.amount_brl)}</strong></td>
              <td>
                ${s.split_mode === 'sla_shared_split'
                  ? `<span class="badge badge-warn">Split SLA (${s.rca_share_pct}%/${100 - s.rca_share_pct}%)</span>`
                  : `<span class="badge badge-ok">100% Carteira RCA</span>`}
              </td>
              <td>
                <strong class="text-success">${fmtBRL(s.commission_brl)}</strong>
                ${s.split_mode === 'sla_shared_split'
                  ? `<div style="font-size:0.72rem; color:var(--text-muted);">RCA: ${fmtBRL(s.rca_commission_brl)} • Central: ${fmtBRL(s.central_commission_brl)}</div>`
                  : ''}
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>`;
}

function renderFinOpsSubtab() {
  const f = state.finops;
  if (!f) return;

  const b = f.budget;
  const mt = f.metrics;

  const kpiEl = document.getElementById('finops-kpis');
  if (kpiEl) {
    kpiEl.innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Consumo vs. Teto Mensal</div>
        <div class="kpi-value">${fmtBRL(b.current_spend_brl)} <span style="font-size:0.85rem; color:var(--text-muted); font-weight:600;">/ ${fmtBRL(b.monthly_budget_brl)}</span></div>
        <div class="kpi-spark"><div class="kpi-spark-bar" style="width:${Math.min(100, Math.max(4, b.usage_pct))}%"></div></div>
        <div class="kpi-foot">
          <span class="trend-chip ${b.is_over_threshold ? 'danger' : 'up'}">${b.usage_pct}% utilizado</span>
          <span class="text-muted">${b.enforce_hard_cap ? 'Hard-Cap Ativo' : 'Sem bloqueio'}</span>
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">ROI de Mensageria Oficial</div>
        <div class="kpi-value">${mt.roi_multiplier > 0 ? `${mt.roi_multiplier}x` : '—'}</div>
        <div class="kpi-foot">
          <span class="trend-chip up">${fmtBRL(mt.attributed_sales_brl)} convertidos</span>
          <span class="text-muted">${mt.outbound_messages} envios</span>
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Custo por Lead Qualificado</div>
        <div class="kpi-value">${fmtBRL(mt.cost_per_qualified_lead_brl)}</div>
        <div class="kpi-foot">
          <span class="trend-chip info">${mt.qualified_leads} leads qualificados</span>
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Templates WABA Aprovados</div>
        <div class="kpi-value">${f.templates.length}</div>
        <div class="kpi-foot">
          <span class="trend-chip up">Ativos corporativos oficiais</span>
        </div>
      </div>
    `;
  }

  const fbBudget = document.getElementById('fb-budget');
  if (fbBudget && document.activeElement !== fbBudget) {
    fbBudget.value = b.monthly_budget_brl;
    document.getElementById('fb-threshold').value = b.alert_threshold_pct;
    document.getElementById('fb-hardcap').checked = b.enforce_hard_cap;
  }

  recalcFinOpsSimulator();

  const tplGrid = document.getElementById('finops-templates-grid');
  if (tplGrid) {
    tplGrid.innerHTML = f.templates.map(t => `
      <div class="template-card">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
          <strong style="font-family:monospace; font-size:0.86rem;">${esc(t.name)}</strong>
          <div style="display:flex; gap:5px;">
            <span class="badge ${t.category === 'MARKETING' ? 'badge-purple' : 'badge-info'}">${esc(t.category)}</span>
            <span class="badge badge-ok">${fmtBRL(t.unit_cost_brl)} / msg</span>
          </div>
        </div>
        <div class="template-body-preview">${esc(t.body_text)}</div>
        ${(t.quick_replies && t.quick_replies.length) ? `
          <div class="quick-replies-row">
            ${t.quick_replies.map(q => `<span class="badge badge-neutral">Botão: ${esc(q)}</span>`).join('')}
          </div>
        ` : ''}
        ${t.reclassification_warning ? `
          <div class="badge badge-warn" style="white-space:normal; line-height:1.35; padding:6px 10px; border-radius:8px;">
            ${esc(t.reclassification_warning)}
          </div>
        ` : ''}
        <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.75rem; color:var(--text-muted); margin-top:auto; padding-top:6px; border-top:1px solid var(--border-subtle);">
          <span>Marca: ${esc(t.brand)} • ${esc(t.status)}</span>
          <span>Disparos: <strong>${t.sent_count || 0}</strong> (${fmtBRL(t.total_cost_brl || 0)})</span>
        </div>
      </div>
    `).join('');
  }
}

function recalcFinOpsSimulator() {
  const u = Number(document.getElementById('sim-vol-utility')?.value || 0);
  const s = Number(document.getElementById('sim-vol-service')?.value || 0);
  const a = Number(document.getElementById('sim-vol-auth')?.value || 0);
  const m = Number(document.getElementById('sim-vol-mkt')?.value || 0);

  const cU = u * WA_PRICING_BR.UTILITY;
  const cS = s * WA_PRICING_BR.SERVICE;
  const cA = a * WA_PRICING_BR.AUTHENTICATION;
  const cM = m * WA_PRICING_BR.MARKETING;
  const total = cU + cS + cA + cM;

  const projEl = document.getElementById('sim-projected-brl');
  if (projEl) projEl.textContent = fmtBRL(total);
  const brkEl = document.getElementById('sim-vol-breakdown');
  if (brkEl) {
    brkEl.textContent = `Utility ${fmtBRL(cU)} • Service ${fmtBRL(cS)} • Auth ${fmtBRL(cA)} • Marketing ${fmtBRL(cM)} (${u + s + a + m} msgs)`;
  }
}

async function submitFinOpsBudget(e) {
  e.preventDefault();
  try {
    await api('/api/whatsapp/budget', {
      method: 'POST',
      body: JSON.stringify({
        market: 'BR',
        monthly_budget_brl: Number(document.getElementById('fb-budget').value),
        alert_threshold_pct: Number(document.getElementById('fb-threshold').value),
        enforce_hard_cap: document.getElementById('fb-hardcap').checked,
      }),
    });
    showToast('Política FinOps salva', 'Teto orçamentário mensal atualizado com auditoria.');
    await loadAll();
  } catch (err) {
    showToast('Bloqueio RBAC / FinOps', err.message, 'error');
  }
}

async function submitTemplateForm(e) {
  e.preventDefault();
  const replies = document.getElementById('mtpl-replies').value.split(',').map(s => s.trim()).filter(Boolean);
  try {
    const res = await api('/api/whatsapp/templates', {
      method: 'POST',
      body: JSON.stringify({
        name: document.getElementById('mtpl-name').value,
        brand: document.getElementById('mtpl-brand').value,
        category: document.getElementById('mtpl-category').value,
        body_text: document.getElementById('mtpl-body').value,
        quick_replies: replies,
      }),
    });
    closeModal('modal-template');
    e.target.reset();
    if (res.reclassification_warning) {
      showToast('Template criado com Alerta Meta', res.reclassification_warning, 'warn');
    } else {
      showToast('Template homologado', `Template '${res.name}' disponível para disparos oficiais.`);
    }
    await loadAll();
  } catch (err) {
    showToast('Erro ao homologar template', err.message, 'error');
  }
}

/* =========================================================================
   6. AUDITORIA & EXPORTAÇÃO DE RELATÓRIOS
   ========================================================================= */
let auditDebounceTimer = null;

function switchAuditSubtab(sub, btnEl) {
  document.querySelectorAll('#mod-audit .subtab-btn').forEach(b => b.classList.remove('active'));
  btnEl.classList.add('active');
  document.getElementById('audit-sub-operations').style.display = sub === 'operations' ? 'block' : 'none';
  document.getElementById('audit-sub-ownership').style.display = sub === 'ownership' ? 'block' : 'none';
}

function buildAuditQueryURL() {
  const params = new URLSearchParams({ limit: '200' });
  const q = document.getElementById('audit-q')?.value?.trim();
  const actor = document.getElementById('audit-actor')?.value?.trim();
  const entity = document.getElementById('audit-entity')?.value;
  const from = document.getElementById('audit-from')?.value;
  const to = document.getElementById('audit-to')?.value;
  if (q) params.set('q', q);
  if (actor) params.set('actor', actor);
  if (entity) params.set('entity_type', entity);
  if (from) params.set('date_from', from);
  if (to) params.set('date_to', to);
  return `/api/audit?${params.toString()}`;
}

function applyAuditFiltersDebounced() {
  clearTimeout(auditDebounceTimer);
  auditDebounceTimer = setTimeout(fetchFilteredAudit, 260);
}

async function fetchFilteredAudit() {
  try {
    state.audit = await api(buildAuditQueryURL());
    renderAuditModule();
  } catch (err) {
    showToast('Erro ao filtrar auditoria', err.message, 'error');
  }
}

function resetAuditFilters() {
  ['audit-q', 'audit-actor', 'audit-entity', 'audit-from', 'audit-to'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = '';
  });
  fetchFilteredAudit();
}

function renderAuditModule() {
  document.getElementById('audit-count-badge').textContent = `${state.audit.length} evento(s)`;
  const opEl = document.getElementById('audit-table-container');

  if (!state.audit.length) {
    opEl.innerHTML = emptyStateHTML('Nenhum registro de auditoria', 'Ajuste os filtros de período/usuário para consultar eventos.');
  } else {
    opEl.innerHTML = `
      <div class="table-container">
        <table>
          <thead>
            <tr><th>ID / Data</th><th>Usuário / Ator</th><th>Operação</th><th>Entidade</th><th>Payload Auditado</th></tr>
          </thead>
          <tbody>
            ${state.audit.map(a => `
              <tr>
                <td style="white-space:nowrap;"><strong>#${a.id}</strong><div style="font-size:0.73rem; color:var(--text-muted);">${fmtDate(a.created_at)}</div></td>
                <td><span class="badge badge-neutral">${esc(a.actor)}</span></td>
                <td><strong>${esc(ACTION_LABELS[a.action] || a.action)}</strong><div style="font-size:0.72rem; color:var(--text-muted);">${esc(a.action)}</div></td>
                <td><span class="badge badge-info">${esc(a.entity_type)} #${esc(a.entity_id ?? '—')}</span></td>
                <td style="font-family:monospace; font-size:0.75rem; color:var(--text-secondary); max-width:440px; word-break:break-word;">${esc(a.details_json)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`;
  }

  const ownEl = document.getElementById('ownership-history-table-container');
  if (!state.ownershipHistory.length) {
    ownEl.innerHTML = emptyStateHTML('Nenhuma alteração de carteira registrada', 'As atribuições e transferências de propriedade RCA aparecerão aqui.');
  } else {
    ownEl.innerHTML = `
      <div class="table-container">
        <table>
          <thead>
            <tr><th>Data / Hora</th><th>Contato / Empresa</th><th>RCA Anterior</th><th>Novo RCA Proprietário</th><th>Decisor</th><th>Motivo / Evidência</th></tr>
          </thead>
          <tbody>
            ${state.ownershipHistory.map(h => `
              <tr>
                <td style="white-space:nowrap; color:var(--text-muted);">${fmtDate(h.created_at)}</td>
                <td><strong>${esc(h.contact_name || `#${h.contact_id}`)}</strong><div style="font-size:0.73rem; color:var(--text-muted);">${esc(h.company_name || '')}</div></td>
                <td>${h.previous_rca_name ? `${esc(h.previous_rca_name)} (${esc(h.previous_rca_code)})` : '<span style="color:var(--text-muted);">Sem carteira</span>'}</td>
                <td>${h.new_rca_name ? `<span class="badge badge-ok">${esc(h.new_rca_code)}</span> ${esc(h.new_rca_name)}` : '<span class="badge badge-neutral">Carteira Livre</span>'}</td>
                <td><strong>${esc(h.decided_by)}</strong></td>
                <td>${esc(h.reason)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`;
  }
}

function exportAuditReport(format) {
  const isOwnership = document.getElementById('audit-sub-ownership').style.display !== 'none';
  const rows = isOwnership ? state.ownershipHistory : state.audit;
  if (!rows.length) {
    showToast('Nada para exportar', 'Não há registros no filtro atual.', 'warn');
    return;
  }

  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
  const prefix = isOwnership ? 'lux-historico-propriedade' : 'lux-auditoria-operacoes';

  if (format === 'json') {
    downloadBlob(JSON.stringify(rows, null, 2), `${prefix}-${stamp}.json`, 'application/json');
  } else {
    const keys = Object.keys(rows[0]);
    const csvLines = [
      keys.join(','),
      ...rows.map(r => keys.map(k => `"${String(r[k] ?? '').replace(/"/g, '""')}"`).join(',')),
    ];
    downloadBlob('\uFEFF' + csvLines.join('\n'), `${prefix}-${stamp}.csv`, 'text/csv;charset=utf-8;');
  }
  showToast('Relatório exportado', `Arquivo ${format.toUpperCase()} gerado com ${rows.length} registros.`);
}

function downloadBlob(content, filename, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/* =========================================================================
   FORM SUBMISSIONS & DEMO SEED
   ========================================================================= */
async function seedDemo() {
  try {
    const res = await api('/api/demo/seed', { method: 'POST' });
    if (res.status === 'seeded') {
      showToast('Ambiente Demo Populado', 'RCAs, empresas, conflitos de saneamento, conversas SDR e vendas foram criados.');
    } else {
      showToast('Base já populada', 'Os dados operacionais já estão carregados na plataforma.', 'info');
    }
    await loadAll();
  } catch (err) {
    showToast('Erro ao popular demo', err.message, 'error');
  }
}

async function submitSingleContact(e) {
  e.preventDefault();
  try {
    const res = await api('/api/sanitization/ingest', {
      method: 'POST',
      body: JSON.stringify([{
        company_name: document.getElementById('mc-company').value,
        company_cnpj: document.getElementById('mc-cnpj').value || null,
        brand: document.getElementById('mc-brand').value || 'MarcaPiloto',
        contact_name: document.getElementById('mc-name').value,
        role: document.getElementById('mc-role').value || null,
        email: document.getElementById('mc-email').value || null,
        phone: document.getElementById('mc-phone').value,
        rca_code: document.getElementById('mc-rca').value || null,
        source: 'cadastro_manual_lux',
        opt_in: document.getElementById('mc-optin').checked,
        opt_in_source: 'cadastro_manual_lux',
      }]),
    });
    const item = res.results[0];
    closeModal('modal-contact');
    e.target.reset();
    showToast(
      'Contato saneado com sucesso',
      `Classificação: ${CLS_META[item.classification]?.label || item.classification}${item.review_id ? ` • Enviado à Revisão #${item.review_id}` : ''}`,
      item.review_id ? 'warn' : 'ok'
    );
    await loadAll();
  } catch (err) {
    showToast('Falha no saneamento', err.message, 'error');
  }
}

async function submitRCAForm(e) {
  e.preventDefault();
  const phones = document.getElementById('mrca-phones').value.split(',').map(s => s.trim()).filter(Boolean);
  try {
    await api('/api/rcas', {
      method: 'POST',
      body: JSON.stringify({
        code: document.getElementById('mrca-code').value,
        name: document.getElementById('mrca-name').value,
        email: document.getElementById('mrca-email').value || null,
        region: document.getElementById('mrca-region').value || null,
        phones,
      }),
    });
    closeModal('modal-rca');
    e.target.reset();
    showToast('RCA cadastrado', 'Representante e telefones anti-colisão ativos.');
    await loadAll();
  } catch (err) {
    showToast('Erro ao cadastrar RCA', err.message, 'error');
  }
}

async function submitCentralForm(e) {
  e.preventDefault();
  try {
    await api('/api/centrals', {
      method: 'POST',
      body: JSON.stringify({
        label: document.getElementById('mcen-label').value,
        phone: document.getElementById('mcen-phone').value,
        evidence_source: document.getElementById('mcen-evidence').value,
      }),
    });
    closeModal('modal-central');
    e.target.reset();
    showToast('Central homologada', 'Número registrado na lista de centrais compartilhadas legítimas.');
    await loadAll();
  } catch (err) {
    showToast('Erro ao homologar central', err.message, 'error');
  }
}

async function submitReviewDecision(e) {
  e.preventDefault();
  const id = document.getElementById('mres-id').value;
  const action = document.getElementById('mres-action').value;
  const rcaVal = document.getElementById('mres-rca-id').value;
  try {
    await api(`/api/reviews/${id}/resolve`, {
      method: 'POST',
      body: JSON.stringify({
        resolution_action: action,
        resolution_note: document.getElementById('mres-note').value,
        resolved_by: document.getElementById('mres-by').value,
        target_rca_id: action === 'assign_rca' && rcaVal ? Number(rcaVal) : null,
      }),
    });
    closeModal('modal-resolve');
    showToast(`Revisão #${id} concluída`, 'Decisão e trilha de auditoria gravadas de forma imutável.');
    await loadAll();
  } catch (err) {
    showToast('Erro ao resolver revisão', err.message, 'error');
  }
}

async function submitTransferRCA(e) {
  e.preventDefault();
  const contactId = Number(document.getElementById('mtr-contact-id').value);
  const rcaVal = document.getElementById('mtr-rca-id').value;
  try {
    await api(`/api/contacts/${contactId}/assign-rca`, {
      method: 'POST',
      body: JSON.stringify({
        rca_id: rcaVal ? Number(rcaVal) : null,
        decided_by: document.getElementById('mtr-by').value,
        reason: document.getElementById('mtr-reason').value,
      }),
    });
    closeModal('modal-transfer-rca');
    showToast('Carteira atualizada', 'Histórico de propriedade e evidência registrados.');
    await loadAll();
    if (document.getElementById('drawer-360').classList.contains('open')) {
      openContact360(contactId);
    }
  } catch (err) {
    showToast('Erro na transferência', err.message, 'error');
  }
}

function generateIdemKey() {
  document.getElementById('ml-idem').value = `evt-${Date.now().toString(36)}`;
}

async function submitLeadForm(e) {
  e.preventDefault();
  try {
    const res = await api('/api/sdr/leads', {
      method: 'POST',
      body: JSON.stringify({
        idempotency_key: document.getElementById('ml-idem').value,
        brand: document.getElementById('ml-brand').value,
        source: document.getElementById('ml-source').value,
        name: document.getElementById('ml-name').value,
        phone: document.getElementById('ml-phone').value,
        company_cnpj: document.getElementById('ml-cnpj').value || null,
        message: document.getElementById('ml-msg').value || null,
        opt_in: document.getElementById('ml-optin').checked,
      }),
    });
    closeModal('modal-lead');
    state.selectedLeadId = res.lead_id;
    if (res.idempotent_replay) {
      showToast('Replay Idempotente Detectado', `Chave já processada anteriormente. Lead #${res.lead_id} retornado sem duplicidade.`, 'warn');
    } else {
      showToast(`Lead #${res.lead_id} processado`, `Status: ${res.status} • Score: ${res.qualification_score}`);
    }
    await loadAll();
    navigateTo('sdr');
  } catch (err) {
    showToast('Conflito de Idempotência / Validação', err.message, 'error');
  }
}

async function submitSaleForm(e) {
  e.preventDefault();
  const leadId = Number(document.getElementById('msale-lead-id').value);
  const rcaVal = document.getElementById('msale-rca-id').value;
  const pct = Number(document.getElementById('msale-rate-pct').value);
  const splitMode = document.getElementById('msale-split-mode')?.value || 'auto';
  const rcaSharePct = Number(document.getElementById('msale-rca-share')?.value || 60);
  try {
    const res = await api('/api/sales/attribute', {
      method: 'POST',
      body: JSON.stringify({
        lead_id: leadId,
        relationship_rca_id: rcaVal ? Number(rcaVal) : null,
        opportunity_owner: document.getElementById('msale-opp-owner').value,
        sale_owner: document.getElementById('msale-sale-owner').value,
        amount_brl: Number(document.getElementById('msale-amount').value),
        commission_rate: pct / 100,
        split_mode: splitMode,
        rca_share_pct: rcaSharePct,
      }),
    });
    closeModal('modal-sale');
    const splitInfo = res.split_mode === 'sla_shared_split'
      ? `Split SLA: RCA ${fmtBRL(res.rca_commission_brl)} / Central ${fmtBRL(res.central_commission_brl)}`
      : `100% Carteira RCA: ${fmtBRL(res.commission_brl)}`;
    showToast(`Venda #${res.sale_id} atribuída`, splitInfo);
    await loadAll();
  } catch (err) {
    showToast('Erro ao registrar venda', err.message, 'error');
  }
}

/* Initialization & Events */
document.addEventListener('DOMContentLoaded', () => {
  applyThemePreference(getStoredThemePreference());

  if (window.matchMedia) {
    const mq = window.matchMedia('(prefers-color-scheme: light)');
    const onSchemeChange = () => {
      if (getStoredThemePreference() === 'auto') {
        applyThemePreference('auto');
      }
    };
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', onSchemeChange);
    } else if (typeof mq.addListener === 'function') {
      mq.addListener(onSchemeChange);
    }
  }

  const switcher = document.querySelector('.theme-switcher');
  if (switcher) {
    switcher.addEventListener('keydown', e => {
      if (!['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp'].includes(e.key)) return;
      e.preventDefault();
      const order = ['dark', 'light'];
      const curr = getStoredThemePreference();
      const idx = order.indexOf(curr);
      const nextIdx = (e.key === 'ArrowRight' || e.key === 'ArrowDown')
        ? (idx + 1) % order.length
        : (idx - 1 + order.length) % order.length;
      const nextPref = order[nextIdx];
      setThemePreference(nextPref);
      const nextBtn = switcher.querySelector(`[data-theme-opt="${nextPref}"]`);
      if (nextBtn) nextBtn.focus();
    });
  }

  if (localStorage.getItem('lux_sidebar_collapsed') === '1') {
    document.body.classList.add('sidebar-collapsed');
  }

  document.querySelectorAll('.nav-item').forEach(btn => {
    btn.addEventListener('click', () => navigateTo(btn.dataset.mod));
  });

  const dz = document.getElementById('csv-dropzone');
  if (dz) {
    dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', e => {
      e.preventDefault();
      dz.classList.remove('dragover');
      const file = e.dataTransfer?.files?.[0];
      if (file) {
        const reader = new FileReader();
        reader.onload = ev => {
          document.getElementById('csv-raw-textarea').value = ev.target.result || '';
          parseCSVForMapping();
        };
        reader.readAsText(file, 'UTF-8');
      }
    });
  }

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal-backdrop.open').forEach(m => m.classList.remove('open'));
      closeDrawer360();
    }
  });

  loadAll().then(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('tour') === '1') {
      startDemoTour(0);
    }
  });
});

/* =========================================================================
   INTERACTIVE 6-STEP DEMO TOUR (STRATA INTELLIGENCE)
   ========================================================================= */
const TOUR_STEPS = [
  {
    mod: 'overview',
    title: '1. Visão Geral & Saúde Cadastral',
    desc: 'Aqui a diretoria acompanha em tempo real o Índice de Saúde Cadastral, cobertura de carteira RCA, funil SDR e pendências prioritárias.',
    pitch: 'Argumento-chave: Antes de ligar automação de IA no WhatsApp, o Verus audita a saúde da base e isola conflitos sem destruir dados.',
    actionLabel: 'Carregar Dados Demo (se vazio)',
    actionFn: () => seedDemo(),
  },
  {
    mod: 'sanitization',
    title: '2. Saneamento & Importador CRM-Agnóstico',
    desc: 'Normaliza telefones em E.164, detecta números inválidos, bloqueia colisões com telefones de RCAs e aceita CSVs de qualquer CRM com mapeamento visual.',
    pitch: 'Argumento-chave: Não dependemos de trocar o CRM atual — plugamos como camada inteligente via API ou importação mapeada.',
    actionLabel: 'Abrir Mapeador de Colunas CSV',
    actionFn: () => {
      const btn = document.querySelectorAll('#mod-sanitization .subtab-btn')[1];
      if (btn) switchSanSubtab('import', btn);
      loadSampleCSVForMapper();
    },
  },
  {
    mod: 'reviews',
    title: '3. Fila de Revisão Lado a Lado (VS)',
    desc: 'Quando dois CNPJs compartilham um mesmo telefone ou um número pertence a um representante, o Verus nunca substitui automaticamente por coincidência.',
    pitch: 'Argumento-chave: Elimina guerra de carteira — o gestor compara evidências lado a lado e registra a decisão com justificativa.',
    actionLabel: 'Filtrar Casos Pendentes',
    actionFn: () => {
      const btn = document.querySelector('#mod-reviews .subtab-btn[data-revstatus="pending"]');
      if (btn) setReviewStatusFilter('pending', btn);
    },
  },
  {
    mod: 'contacts',
    title: '4. Visão 360º & Isolamento RBAC (LGPD)',
    desc: 'Separa Empresa, Contato, RCA e Evidências em linha do tempo unificada. Teste no topo trocar de "Diretoria" para "Atendimento Central" ou "RCA-01".',
    pitch: 'Argumento-chave: Prova governança de acesso — a Central atende sem alterar carteira, e cada RCA só enxerga os próprios clientes.',
    actionLabel: 'Abrir Visão 360º do 1º Contato',
    actionFn: () => {
      if (state.contacts.length > 0) openContact360(state.contacts[0].id);
    },
  },
  {
    mod: 'sdr',
    title: '5. Central SDR, Dossiê, SLA & FinOps WABA',
    desc: 'Processa leads de forma idempotente, gera o Dossiê de Passagem de Bastão, resgata SLA expirado (split 60/40) e controla custos Meta sem presumir gratuidade em 24h.',
    pitch: 'Argumento-chave: Teto orçamentário Hard-Cap + alerta de reclassificação UTILITY→MARKETING protegem o caixa na API Oficial.',
    actionLabel: 'Abrir Painel FinOps & Templates',
    actionFn: () => {
      const btn = document.querySelectorAll('#mod-sdr .subtab-btn')[2];
      if (btn) switchSDRSubtab('finops', btn);
    },
  },
  {
    mod: 'audit',
    title: '6. Auditoria Imutável & Exportação',
    desc: 'Toda decisão cadastral, envio WhatsApp, alteração de carteira e cálculo de comissão fica gravado com ator, data e payload exportável em CSV/JSON.',
    pitch: 'Argumento-chave: Lastro completo para resolver qualquer divergência de comissão ou conformidade LGPD em segundos.',
    actionLabel: 'Ver Alterações de Carteira RCA',
    actionFn: () => {
      const btn = document.querySelectorAll('#mod-audit .subtab-btn')[1];
      if (btn) switchAuditSubtab('ownership', btn);
    },
  },
];

let currentTourStep = 0;

function toggleDemoTour() {
  const el = document.getElementById('tour-widget');
  if (el.classList.contains('open')) {
    closeDemoTour();
  } else {
    startDemoTour(currentTourStep);
  }
}

function startDemoTour(stepIdx = 0) {
  currentTourStep = Math.max(0, Math.min(stepIdx, TOUR_STEPS.length - 1));
  document.getElementById('tour-widget').classList.add('open');
  renderTourStep();
}

function closeDemoTour() {
  document.getElementById('tour-widget').classList.remove('open');
}

function renderTourStep() {
  const step = TOUR_STEPS[currentTourStep];
  navigateTo(step.mod);

  document.getElementById('tour-step-badge').textContent = `Passo ${currentTourStep + 1} de ${TOUR_STEPS.length}`;
  document.getElementById('tour-title').textContent = step.title;
  document.getElementById('tour-desc').textContent = step.desc;
  document.getElementById('tour-pitch').innerHTML = esc(step.pitch);

  const actionRow = document.getElementById('tour-action-row');
  actionRow.innerHTML = `<button type="button" class="btn btn-secondary btn-sm" style="width:100%;" onclick="runCurrentTourAction()">⚡ ${esc(step.actionLabel)}</button>`;

  document.getElementById('tour-prev-btn').disabled = currentTourStep === 0;
  document.getElementById('tour-next-btn').textContent = currentTourStep === TOUR_STEPS.length - 1 ? 'Concluir Tour ✓' : 'Próximo →';
}

function runCurrentTourAction() {
  const step = TOUR_STEPS[currentTourStep];
  if (step && typeof step.actionFn === 'function') {
    step.actionFn();
  }
}

function prevTourStep() {
  if (currentTourStep > 0) {
    currentTourStep -= 1;
    renderTourStep();
  }
}

function nextTourStep() {
  if (currentTourStep < TOUR_STEPS.length - 1) {
    currentTourStep += 1;
    renderTourStep();
  } else {
    closeDemoTour();
    showToast('Roteiro concluído', 'Você percorreu os 6 módulos do Verus.');
  }
}
