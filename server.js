const express = require('express');
const cors = require('cors');
const compression = require('compression');
const path = require('path');
const fs = require('fs');

const app = express();
const PORT = parseInt(process.env.PORT, 10) || 80;

// Middleware
app.use(cors());
app.use(compression());
// Aumentar el límite a 100MB para recibir compras e insumos detallados masivos
app.use(express.json({ limit: '100mb' }));
app.use(express.urlencoded({ extended: true, limit: '100mb' }));

// Directorio de persistencia de compras
const DATA_DIR = path.join(__dirname, 'data', 'compras');
if (!fs.existsSync(DATA_DIR)) {
  fs.mkdirSync(DATA_DIR, { recursive: true });
}

// Token de seguridad por defecto para el conector (puede configurarse por variable de entorno)
const CONNECTOR_API_TOKEN = process.env.CONNECTOR_API_TOKEN || 'dc_restodata_secure_token_2026';

// -----------------------------------------------------------------------------
// ENDPOINTS DE SALUD Y ESTADO
// -----------------------------------------------------------------------------
app.get('/api/health', (req, res) => {
  res.json({
    status: 'ok',
    service: 'DC RestoData API & Web',
    server: 'Netcup VPS',
    timestamp: new Date().toISOString()
  });
});

app.get('/api/status', (req, res) => {
  res.json({
    success: true,
    platform: 'DC RestoData v1.0',
    env: process.env.NODE_ENV || 'production',
    uptime: Math.round(process.uptime()),
    serverTime: new Date().toISOString()
  });
});

// -----------------------------------------------------------------------------
// ENDPOINTS DE COMPRAS (MÓDULOS 5 Y 6)
// -----------------------------------------------------------------------------

// POST /api/compras - Recibe compras de proveedores, insumos, almuerzo personal y mermas desde el conector
app.post('/api/compras', (req, res) => {
  try {
    const { empresa_id, period_key, suppliers, supplies, staffLunch, waste, token } = req.body;

    if (!empresa_id || !period_key) {
      return res.status(400).json({ success: false, message: 'Faltan parámetros empresa_id o period_key' });
    }

    // Validación básica de token (si se envía)
    if (token && token !== CONNECTOR_API_TOKEN) {
      console.warn(`[Seguridad] Intento de sincronización con token no válido para empresa ${empresa_id}`);
      return res.status(401).json({ success: false, message: 'Token de sincronización no autorizado' });
    }

    const safeEmpresa = String(empresa_id).replace(/[^a-zA-Z0-9_-]/g, '');
    const safePeriod = String(period_key).replace(/[^a-zA-Z0-9_-]/g, '');
    const filename = `${safeEmpresa}_${safePeriod}.json`;
    const filePath = path.join(DATA_DIR, filename);

    // Si ya existen datos previos, podemos combinarlos o reemplazarlos con la versión consolidada
    let existingData = { suppliers: [], supplies: [], staffLunch: [], waste: [] };
    if (fs.existsSync(filePath)) {
      try {
        existingData = JSON.parse(fs.readFileSync(filePath, 'utf8'));
      } catch (e) {
        existingData = { suppliers: [], supplies: [], staffLunch: [], waste: [] };
      }
    }

    const payloadToSave = {
      empresa_id: safeEmpresa,
      period_key: safePeriod,
      suppliers: Array.isArray(suppliers) ? suppliers : (existingData.suppliers || []),
      supplies: Array.isArray(supplies) ? supplies : (existingData.supplies || []),
      staffLunch: Array.isArray(staffLunch) ? staffLunch : (existingData.staffLunch || []),
      waste: Array.isArray(waste) ? waste : (existingData.waste || []),
      _syncedAt: new Date().toISOString(),
      _recordsCount: {
        suppliers: Array.isArray(suppliers) ? suppliers.length : (existingData.suppliers ? existingData.suppliers.length : 0),
        supplies: Array.isArray(supplies) ? supplies.length : (existingData.supplies ? existingData.supplies.length : 0),
        staffLunch: Array.isArray(staffLunch) ? staffLunch.length : (existingData.staffLunch ? existingData.staffLunch.length : 0),
        waste: Array.isArray(waste) ? waste.length : (existingData.waste ? existingData.waste.length : 0)
      }
    };

    fs.writeFileSync(filePath, JSON.stringify(payloadToSave, null, 2), 'utf8');

    console.log(`[API Netcup] Datos guardados exitosamente: ${payloadToSave._recordsCount.suppliers} facturas, ${payloadToSave._recordsCount.supplies} insumos, ${payloadToSave._recordsCount.staffLunch} almuerzos, ${payloadToSave._recordsCount.waste} mermas para ${safeEmpresa} [${safePeriod}]`);

    return res.json({
      success: true,
      message: 'Compras, insumos y movimientos de almacén sincronizados exitosamente en Netcup VPS',
      recordsCount: payloadToSave._recordsCount,
      timestamp: payloadToSave._syncedAt
    });
  } catch (error) {
    console.error('[API Netcup Error /api/compras POST]:', error);
    return res.status(500).json({ success: false, message: 'Error interno del servidor al guardar compras', error: error.message });
  }
});

// GET /api/compras - Consulta compras para RestoData frontend
app.get('/api/compras', (req, res) => {
  try {
    const { empresa_id, period_key } = req.query;

    if (!empresa_id || !period_key) {
      return res.status(400).json({ success: false, message: 'Parámetros empresa_id y period_key son requeridos' });
    }

    const safeEmpresa = String(empresa_id).replace(/[^a-zA-Z0-9_-]/g, '');
    const safePeriod = String(period_key).replace(/[^a-zA-Z0-9_-]/g, '');
    const filename = `${safeEmpresa}_${safePeriod}.json`;
    const filePath = path.join(DATA_DIR, filename);

    if (!fs.existsSync(filePath)) {
      return res.json({
        success: true,
        empresa_id: safeEmpresa,
        period_key: safePeriod,
        suppliers: [],
        supplies: [],
        staffLunch: [],
        waste: [],
        message: 'Sin compras sincronizadas en Netcup para este período'
      });
    }

    const data = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    return res.json({
      success: true,
      empresa_id: safeEmpresa,
      period_key: safePeriod,
      suppliers: data.suppliers || [],
      supplies: data.supplies || [],
      staffLunch: data.staffLunch || [],
      waste: data.waste || [],
      syncedAt: data._syncedAt || null,
      recordsCount: data._recordsCount || { suppliers: 0, supplies: 0 }
    });
  } catch (error) {
    console.error('[API Netcup Error /api/compras GET]:', error);
    return res.status(500).json({ success: false, message: 'Error al consultar compras', error: error.message });
  }
});

// GET /api/compras/summary - Resumen de compras almacenadas en el servidor
app.get('/api/compras/summary', (req, res) => {
  try {
    if (!fs.existsSync(DATA_DIR)) {
      return res.json({ success: true, count: 0, files: [] });
    }
    const files = fs.readdirSync(DATA_DIR).filter(f => f.endsWith('.json') && !f.startsWith('_'));
    const summary = files.map(f => {
      try {
        const full = path.join(DATA_DIR, f);
        const stat = fs.statSync(full);
        const content = JSON.parse(fs.readFileSync(full, 'utf8'));
        return {
          filename: f,
          empresa_id: content.empresa_id,
          period_key: content.period_key,
          suppliersCount: content._recordsCount ? content._recordsCount.suppliers : (content.suppliers || []).length,
          suppliesCount: content._recordsCount ? content._recordsCount.supplies : (content.supplies || []).length,
          sizeKB: Math.round(stat.size / 1024),
          syncedAt: content._syncedAt
        };
      } catch (err) {
        return { filename: f, error: err.message };
      }
    });
    return res.json({ success: true, count: summary.length, files: summary });
  } catch (e) {
    return res.status(500).json({ success: false, error: e.message });
  }
});

// -----------------------------------------------------------------------------
// ENDPOINTS DE FACTURACIÓN Y CONSULTA POR NIT (ZONA DE PAGOS WOMPI - NETCUP)
// -----------------------------------------------------------------------------
const BILLING_FILE = path.join(DATA_DIR, '_billing_companies.json');

const PLAN_LABELS_MAP = {
  plan_basico: { name: 'Plan Básico', defaultFee: 250000 },
  plan_estandar: { name: 'Plan Estándar', defaultFee: 300000 },
  plan_pro: { name: 'Plan Pro', defaultFee: 350000 },
  plan_premium: { name: 'Plan Pro', defaultFee: 350000 },
  plan_culinario: { name: 'Plan Pro', defaultFee: 350000 },
  plan_bpo: { name: 'Plan BPO (Gestión Delegada)', defaultFee: 0 },
  plan_personalizado: { name: 'Plan Personalizado', defaultFee: 0 }
};

const SEED_BILLING_COMPANIES = [
  {
    id: 'comp_1790372186947_v0pdlrg',
    companyName: 'Restaurante El Pasito',
    nit: '1065594720',
    email: 'elpasito@gmail.com',
    phone: '3004610006',
    servicePlan: 'plan_estandar',
    contractFee: 300000,
    billingPeriod: 'mensual',
    status: 'activa'
  },
  {
    id: 'comp_1791554787598_pwuj82b',
    companyName: 'La Terraza de Melassa',
    nit: '1127942796',
    email: 'melassa@gmail.com',
    phone: '',
    servicePlan: 'plan_estandar',
    contractFee: 300000,
    billingPeriod: 'mensual',
    status: 'activa'
  },
  {
    id: 'comp_1791650197769_rn0xadc',
    companyName: 'Natal Coffee',
    nit: '1143861826',
    email: 'natalcoffee@gmail.com',
    phone: '',
    servicePlan: 'plan_estandar',
    contractFee: 300000,
    billingPeriod: 'mensual',
    status: 'activa'
  },
  {
    id: 'comp_1791651122479_m1xepxt',
    companyName: 'Plazoleta de San Antonio',
    nit: '901422756',
    email: 'pdsa@gmail.com',
    phone: '',
    servicePlan: 'plan_estandar',
    contractFee: 300000,
    billingPeriod: 'mensual',
    status: 'activa'
  },
  {
    id: 'comp_1792866964461_2medpom',
    companyName: 'La Margarita de San Fernando',
    nit: '94522136',
    email: 'lamargarita@gmail.com',
    phone: '',
    servicePlan: 'plan_pro',
    contractFee: 350000,
    billingPeriod: 'mensual',
    status: 'activa'
  }
];

function cleanNitDigits(val) {
  return String(val || '').replace(/[^0-9]/g, '');
}

function readBillingStore() {
  let store = { companies: [], deletedIds: [], updatedAt: null };
  if (fs.existsSync(BILLING_FILE)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(BILLING_FILE, 'utf8'));
      if (parsed && Array.isArray(parsed.companies)) {
        store = {
          companies: parsed.companies,
          deletedIds: Array.isArray(parsed.deletedIds) ? parsed.deletedIds : [],
          updatedAt: parsed.updatedAt || null
        };
      }
    } catch (e) {
      console.warn('[Billing Netcup] Error leyendo store, usando semilla:', e.message);
    }
  }
  const byId = new Map(store.companies.map(c => [c.id, c]));
  const delSet = new Set(store.deletedIds);
  SEED_BILLING_COMPANIES.forEach(seed => {
    if (!delSet.has(seed.id) && !byId.has(seed.id)) {
      byId.set(seed.id, seed);
    }
  });
  store.companies = Array.from(byId.values()).filter(c => !delSet.has(c.id));
  return store;
}

function writeBillingStore(store) {
  fs.writeFileSync(BILLING_FILE, JSON.stringify(store, null, 2), 'utf8');
}

function formatBillingClientPayload(comp) {
  const isLegacyBpo = comp.servicePlan === 'plan_bpo';
  const planKey = (comp.servicePlan === 'plan_culinario' || comp.servicePlan === 'plan_premium' || isLegacyBpo || comp.servicePlan === 'plan_personalizado')
    ? 'plan_pro'
    : (comp.servicePlan || 'plan_estandar');
  const planMeta = PLAN_LABELS_MAP[planKey] || PLAN_LABELS_MAP.plan_estandar;
  const addons = comp.planAddons || {};
  const addonNames = [];
  if (addons.bpo || isLegacyBpo) addonNames.push('+ Gestión BPO');
  if (addons.procesos) addonNames.push('+ DC Procesos');
  if (addons.inventarios) addonNames.push('+ DC Inventarios');
  if (addons.monitorPos) addonNames.push('+ Monitor POS');
  const addonsSuffix = addonNames.length > 0 ? ` (${addonNames.join(' ')})` : '';
  const monto = Number(comp.contractFee) > 0 ? Number(comp.contractFee) : (planMeta.defaultFee || 300000);

  const isQuincenal = String(comp.billingPeriod || '').toLowerCase() === 'quincenal';
  const dia1 = Number(comp.billingDay) || (isQuincenal ? 15 : 1);
  const dia2 = isQuincenal ? (Number(comp.billingDay2) || (dia1 <= 15 ? dia1 + 15 : 30)) : null;

  return {
    id: comp.id,
    nit: String(comp.nit || '').trim(),
    nombre: String(comp.companyName || 'Cliente DC RestoData').trim(),
    plataforma: 'DC RestoData',
    plan: planMeta.name + addonsSuffix,
    tipo: isQuincenal ? 'quincenal' : 'mensual',
    monto: monto,
    frecuencia: isQuincenal ? `Pago Quincenal (Días ${dia1} y ${dia2})` : `Pago Mensual (Día ${dia1})`,
    diasCorte: isQuincenal ? [dia1, dia2] : [dia1],
    concepto: `${isQuincenal ? 'Cuota Quincenal' : 'Suscripción Mensual'} DC RestoData — ${planMeta.name}${addonsSuffix}`,
    email: String(comp.email || '').trim(),
    telefono: String(comp.phone || '').trim(),
    fechaCorte: comp.contractExpiryDate || null,
    estado: comp.status || 'activa'
  };
}

// POST /api/billing/sync-companies - Sincroniza empresas y tarifas desde RestoData al servidor Netcup
app.post('/api/billing/sync-companies', (req, res) => {
  try {
    const incoming = Array.isArray(req.body?.companies) ? req.body.companies : [];
    const incomingDeleted = Array.isArray(req.body?.deletedIds) ? req.body.deletedIds : [];
    const store = readBillingStore();
    const delSet = new Set([...store.deletedIds, ...incomingDeleted]);
    const byId = new Map(store.companies.map(c => [c.id, c]));

    incoming.forEach(c => {
      if (!c || !c.id || delSet.has(c.id)) return;
      const nitDigits = cleanNitDigits(c.nit);
      if (!nitDigits) return;
      const prev = byId.get(c.id) || {};
      const incomingTs = Number(c._updatedAt) || 0;
      const prevTs = Number(prev._updatedAt) || 0;
      if (prevTs > 0 && incomingTs > 0 && incomingTs < prevTs) return;

      byId.set(c.id, {
        id: String(c.id),
        companyName: String(c.companyName || prev.companyName || 'Empresa').trim(),
        nit: String(c.nit || prev.nit || '').trim(),
        email: String(c.email || prev.email || '').trim().toLowerCase(),
        phone: String(c.phone || prev.phone || '').trim(),
        servicePlan: String(c.servicePlan || prev.servicePlan || 'plan_estandar'),
        planAddons: c.planAddons || prev.planAddons || { bpo: false, bpoFee: 0, procesos: false, procesosFee: 0, inventarios: false, inventariosFee: 0, monitorPos: false, monitorPosFee: 0 },
        contractFee: Number(c.contractFee !== undefined ? c.contractFee : (prev.contractFee || 0)) || 0,
        billingPeriod: String(c.billingPeriod || prev.billingPeriod || 'mensual'),
        billingDay: Number(c.billingDay || prev.billingDay || 1) || 1,
        billingDay2: (String(c.billingPeriod || prev.billingPeriod || 'mensual') === 'quincenal')
          ? (Number(c.billingDay2 !== undefined ? c.billingDay2 : prev.billingDay2) || null)
          : null,
        contractExpiryDate: c.contractExpiryDate || prev.contractExpiryDate || null,
        status: String(c.status || prev.status || 'activa'),
        _updatedAt: incomingTs || Date.now()
      });
    });

    const finalStore = {
      companies: Array.from(byId.values()).filter(c => !delSet.has(c.id)),
      deletedIds: Array.from(delSet),
      updatedAt: new Date().toISOString()
    };

    writeBillingStore(finalStore);
    return res.json({
      success: true,
      count: finalStore.companies.length,
      updatedAt: finalStore.updatedAt
    });
  } catch (error) {
    console.error('[API Netcup Error /api/billing/sync-companies]:', error);
    return res.status(500).json({ success: false, message: 'Error sincronizando directorio de pagos', error: error.message });
  }
});

// GET /api/billing/lookup?nit=1143861826 - Consulta pública por NIT para la Zona de Pagos Wompi
app.get('/api/billing/lookup', (req, res) => {
  try {
    const rawNit = String(req.query.nit || '').trim();
    const nitQuery = cleanNitDigits(rawNit);
    if (!nitQuery) {
      return res.status(400).json({ success: false, found: false, message: 'Parámetro nit requerido' });
    }

    const store = readBillingStore();
    const activeCompanies = store.companies.filter(c => (c.status || 'activa') !== 'terminada' && cleanNitDigits(c.nit).length >= 5);

    // 1. Coincidencia exacta de dígitos
    let match = activeCompanies.find(c => cleanNitDigits(c.nit) === nitQuery);

    // 2. Coincidencia tolerando dígito de verificación (1 dígito de diferencia al final)
    if (!match && nitQuery.length >= 6) {
      match = activeCompanies.find(c => {
        const stored = cleanNitDigits(c.nit);
        if (stored.length < 6) return false;
        const diff = Math.abs(stored.length - nitQuery.length);
        return diff <= 1 && (nitQuery.startsWith(stored) || stored.startsWith(nitQuery));
      });
    }

    if (!match) {
      return res.json({ success: true, found: false, source: 'netcup' });
    }

    return res.json({
      success: true,
      found: true,
      source: 'netcup',
      cliente: formatBillingClientPayload(match)
    });
  } catch (error) {
    console.error('[API Netcup Error /api/billing/lookup]:', error);
    return res.status(500).json({ success: false, found: false, message: 'Error consultando NIT en Netcup' });
  }
});

// GET /api/billing/companies - Listado público seguro (sin contraseñas) para verificación
app.get('/api/billing/companies', (req, res) => {
  try {
    const store = readBillingStore();
    return res.json({
      success: true,
      count: store.companies.length,
      updatedAt: store.updatedAt,
      companies: store.companies.map(formatBillingClientPayload)
    });
  } catch (error) {
    return res.status(500).json({ success: false, message: error.message });
  }
});

// -----------------------------------------------------------------------------
// ENDPOINTS DE RECETARIO Y FICHAS TÉCNICAS (SINCRONIZACIÓN AUTOMÁTICA POS -> NETCUP)
// -----------------------------------------------------------------------------
function getRecipesFilePath(empresaId) {
  const safeEmpresa = String(empresaId || '').replace(/[^a-zA-Z0-9_-]/g, '');
  return path.join(DATA_DIR, `_recetas_${safeEmpresa}.json`);
}

function normalizeRecipeKey(name) {
  return String(name || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ');
}

// POST /api/recetas - Recibe recetas desde Conector_RestoData (POS) o desde la interfaz web
app.post('/api/recetas', (req, res) => {
  try {
    const { empresa_id, recipes, source, token } = req.body || {};
    if (!empresa_id || !Array.isArray(recipes)) {
      return res.status(400).json({ success: false, message: 'Se requieren empresa_id y un arreglo recipes' });
    }

    if (token && token !== CONNECTOR_API_TOKEN) {
      return res.status(401).json({ success: false, message: 'Token de sincronización no autorizado' });
    }

    const safeEmpresa = String(empresa_id).replace(/[^a-zA-Z0-9_-]/g, '');
    const filePath = getRecipesFilePath(safeEmpresa);
    const syncSource = String(source || 'pos_connector');

    let existingRecipes = [];
    if (fs.existsSync(filePath)) {
      try {
        const parsed = JSON.parse(fs.readFileSync(filePath, 'utf8'));
        if (parsed && Array.isArray(parsed.recipes)) {
          existingRecipes = parsed.recipes;
        }
      } catch (e) {
        existingRecipes = [];
      }
    }

    let finalRecipes = [];
    if (syncSource === 'web_manual') {
      // Guardado directo desde el editor web del Recetario: respeta la lista exacta
      finalRecipes = recipes;
    } else {
      // Fusión inteligente desde Conector POS (Soft Restaurant):
      // 1. Mantiene las recetas creadas manualmente en la web
      // 2. Actualiza ingredientes, cantidades, precios y costos del POS preservando notas, tiempos y porciones editados en web
      const existingByPosId = new Map();
      const existingByName = new Map();
      const manualOnly = [];

      existingRecipes.forEach(r => {
        if (!r) return;
        if (r.posProductId) existingByPosId.set(String(r.posProductId).trim(), r);
        existingByName.set(normalizeRecipeKey(r.name), r);
        if (!r.posProductId && r.source !== 'pos_connector') {
          manualOnly.push(r);
        }
      });

      const mergedPos = [];
      const seenNames = new Set();

      recipes.forEach(inc => {
        if (!inc || !inc.name) return;
        const posId = inc.posProductId ? String(inc.posProductId).trim() : '';
        const normName = normalizeRecipeKey(inc.name);
        const prev = (posId && existingByPosId.get(posId)) || existingByName.get(normName) || null;

        const cleanIngredients = Array.isArray(inc.ingredients)
          ? inc.ingredients.map(ing => {
              const qty = Number(ing.qty) || 0;
              const unitCost = Number(ing.unitCost) || 0;
              const subtotal = Number(ing.subtotal) || Math.round(qty * unitCost);
              return {
                name: String(ing.name || 'Insumo').trim(),
                qty,
                unit: String(ing.unit || 'und').trim(),
                unitCost: Math.round(unitCost * 100) / 100,
                subtotal: Math.round(subtotal)
              };
            }).filter(ing => ing.qty > 0)
          : [];

        const salePrice = Number(inc.salePrice) > 0
          ? Math.round(Number(inc.salePrice))
          : (prev && Number(prev.salePrice) > 0 ? Number(prev.salePrice) : 0);

        const hasCustomNotes = prev && prev.notes && !String(prev.notes).startsWith('Sincronizada automáticamente desde Soft Restaurant');
        const hasCustomPortion = prev && prev.portion && prev.portion !== '1 porción';
        const hasCustomPrepTime = prev && prev.prepTime && prev.prepTime !== '15 min';

        mergedPos.push({
          id: (prev && prev.id) || inc.id || `rec_pos_${posId || Date.now()}_${mergedPos.length}`,
          posProductId: posId || (prev ? prev.posProductId : ''),
          name: String(inc.name).trim(),
          category: String(inc.category || (prev && prev.category) || 'General').trim(),
          portion: hasCustomPortion ? prev.portion : String(inc.portion || '1 porción').trim(),
          prepTime: hasCustomPrepTime ? prev.prepTime : String(inc.prepTime || '15 min').trim(),
          salePrice,
          suggestedMargin: (prev && Number(prev.suggestedMargin) > 0) ? Number(prev.suggestedMargin) : (Number(inc.suggestedMargin) || 68),
          notes: hasCustomNotes ? prev.notes : String(inc.notes || 'Sincronizada automáticamente desde Soft Restaurant POS.'),
          source: 'pos_connector',
          ingredients: cleanIngredients,
          _posSyncedAt: new Date().toISOString()
        });
        seenNames.add(normName);
      });

      const keptManual = manualOnly.filter(m => !seenNames.has(normalizeRecipeKey(m.name)));
      finalRecipes = [...mergedPos, ...keptManual];
    }

    const payloadToSave = {
      empresa_id: safeEmpresa,
      source: syncSource,
      count: finalRecipes.length,
      syncedAt: new Date().toISOString(),
      recipes: finalRecipes
    };

    fs.writeFileSync(filePath, JSON.stringify(payloadToSave, null, 2), 'utf8');
    console.log(`[API Netcup Recetas] ${finalRecipes.length} recetas guardadas para ${safeEmpresa} (fuente: ${syncSource})`);

    return res.json({
      success: true,
      empresa_id: safeEmpresa,
      count: finalRecipes.length,
      syncedAt: payloadToSave.syncedAt,
      message: `${finalRecipes.length} recetas sincronizadas en Netcup VPS`
    });
  } catch (error) {
    console.error('[API Netcup Error /api/recetas POST]:', error);
    return res.status(500).json({ success: false, message: 'Error guardando recetas en Netcup', error: error.message });
  }
});

// GET /api/recetas?empresa_id=... - Consulta catálogo de recetas almacenado en Netcup VPS
app.get('/api/recetas', (req, res) => {
  try {
    const empresa_id = req.query.empresa_id;
    if (!empresa_id) {
      return res.status(400).json({ success: false, message: 'Parámetro empresa_id requerido' });
    }
    const safeEmpresa = String(empresa_id).replace(/[^a-zA-Z0-9_-]/g, '');
    const filePath = getRecipesFilePath(safeEmpresa);

    if (!fs.existsSync(filePath)) {
      return res.json({
        success: true,
        empresa_id: safeEmpresa,
        count: 0,
        syncedAt: null,
        recipes: []
      });
    }

    const data = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    return res.json({
      success: true,
      empresa_id: safeEmpresa,
      count: Array.isArray(data.recipes) ? data.recipes.length : 0,
      syncedAt: data.syncedAt || null,
      source: data.source || 'pos_connector',
      recipes: Array.isArray(data.recipes) ? data.recipes : []
    });
  } catch (error) {
    console.error('[API Netcup Error /api/recetas GET]:', error);
    return res.status(500).json({ success: false, message: 'Error consultando recetas en Netcup', error: error.message });
  }
});

// -----------------------------------------------------------------------------
// SERVIR ARCHIVOS ESTÁTICOS DEL FRONTEND
// -----------------------------------------------------------------------------
app.use(express.static(path.join(__dirname), {
  etag: true,
  maxAge: '1h',
  setHeaders: (res, pathHeader) => {
    // Para archivos críticos no cachear de forma agresiva
    if (pathHeader.endsWith('index.html') || pathHeader.endsWith('sw.js')) {
      res.setHeader('Cache-Control', 'no-cache, no-store, must-revalidate');
    }
  }
}));

// Fallback SPA
app.get('*', (req, res) => {
  res.sendFile(path.join(__dirname, 'index.html'));
});

// Iniciar servidor en el puerto configurado (y opcionalmente en el puerto 3000 como fallback)
const mainServer = app.listen(PORT, '0.0.0.0', () => {
  console.log(`🚀 DC RestoData Server ejecutándose en puerto principal ${PORT}`);
});

// Si el puerto principal no es 3000, escuchar también en 3000 para compatibilidad universal con Traefik
if (PORT !== 3000) {
  try {
    app.listen(3000, '0.0.0.0', () => {
      console.log(`🚀 DC RestoData Server escuchando adicionalmente en puerto 3000 (puerto Traefik fallback)`);
    }).on('error', (err) => {
      // Si el puerto 3000 está ocupado, no pasa nada, el puerto principal sigue activo
      console.log('Nota puerto 3000:', err.message);
    });
  } catch (e) {}
}
