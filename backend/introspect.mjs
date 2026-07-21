#!/usr/bin/env node
/**
 * Shopify Admin GraphQL API Introspection v2
 * Discovers queryable fields on Product and nested types.
 * Uses direct schema type lookup rather than field-level walking.
 */

import https from 'https';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// ── Config ────────────────────────────────────────────────────────────
function loadEnv() {
  const envPath = path.resolve(__dirname, '..', '.env');
  const content = fs.readFileSync(envPath, 'utf-8');
  const env = {};
  for (const line of content.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('//')) continue;
    const eqIdx = trimmed.indexOf('=');
    if (eqIdx === -1) continue;
    env[trimmed.slice(0, eqIdx).trim()] = trimmed.slice(eqIdx + 1).trim();
  }
  return env;
}

const env = loadEnv();
const STORE_URL = process.env.SHOPIFY_STORE_URL || env.SHOPIFY_STORE_URL;
const ADMIN_TOKEN = process.env.SHOPIFY_ACCESS_TOKEN || env.SHOPIFY_ACCESS_TOKEN;
const API_VERSION = process.env.SHOPIFY_API_VERSION || '2024-10';
const API_ENDPOINT = `https://${STORE_URL}/admin/api/${API_VERSION}/graphql.json`;

function graphqlRequest(query, description = '') {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify({ query });
    const options = {
      hostname: new URL(API_ENDPOINT).hostname,
      path: new URL(API_ENDPOINT).pathname,
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(data),
        'X-Shopify-Access-Token': ADMIN_TOKEN,
      },
      timeout: 30000,
    };
    const req = https.request(options, (res) => {
      let body = '';
      res.on('data', (chunk) => { body += chunk; });
      res.on('end', () => {
        try {
          const result = JSON.parse(body);
          if (result.errors) console.error(`  ⚠  GraphQL errors [${description}]:`, JSON.stringify(result.errors).slice(0, 500));
          resolve(result.data || null);
        } catch (e) {
          console.error(`  ❌ Parse error [${description}]: ${e.message}`);
          resolve(null);
        }
      });
    });
    req.on('error', (e) => { console.error(`  ❌ Request error [${description}]: ${e.message}`); resolve(null); });
    req.on('timeout', () => { req.destroy(); console.error(`  ❌ Timeout [${description}]`); resolve(null); });
    req.write(data);
    req.end();
  });
}

function findType(schema, name) {
  if (!schema?.__schema?.types) return null;
  return schema.__schema.types.find(t => t.name === name) || null;
}

function formatType(t) {
  if (!t) return 'Unknown';
  if (t.kind === 'NON_NULL') return `${formatType(t.ofType)}!`;
  if (t.kind === 'LIST') return `[${formatType(t.ofType)}]`;
  return t.name || 'Unknown';
}

function classifyField(name, description) {
  const nl = name.toLowerCase();
  if (name === 'id' || name === 'legacyResourceId' || name.endsWith('Id') ||
      ['sku', 'barcode', 'upc', 'ean', 'isbn'].includes(name))
    return 'identifier';
  if (['price', 'inventory', 'available', 'stock', 'quantity', 'compareAtPrice',
       'displayName', 'presentmentPrices', 'unitPrice'].some(k => nl.includes(k)))
    return 'volatile';
  return 'static';
}

function getClassificationEmoji(cls)        { return { static: '📄', volatile: '⚡', identifier: '🔑' }[cls] || '📄'; }
function getClassificationLabel(cls)        { return { static: 'static (embed)', volatile: 'volatile (live fetch)', identifier: 'identifier (join key)' }[cls] || 'static (embed)'; }

function getFieldsForType(schema, typeName) {
  const t = findType(schema, typeName);
  if (!t || !t.fields) return [];
  return t.fields
    .filter(f => !f.name.startsWith('__'))
    .map(f => ({
      name: f.name,
      type: formatType(f.type),
      description: (f.description || '').trim(),
    }));
}

function printTable(title, fields) {
  if (!fields || fields.length === 0) {
    console.log(`\n### ${title}\n\n_No fields found._\n`);
    return;
  }
  console.log(`\n### ${title}\n`);
  console.log('| Field | Type | Classification | Description |');
  console.log('|-------|------|---------------|-------------|');
  const sorted = [...fields].sort((a, b) => {
    const order = { static: 0, volatile: 1, identifier: 2 };
    const ca = classifyField(a.name, a.description);
    const cb = classifyField(b.name, b.description);
    if (order[ca] !== order[cb]) return order[ca] - order[cb];
    return a.name.localeCompare(b.name);
  });
  for (const f of sorted) {
    const cls = classifyField(f.name, f.description);
    const desc = f.description ? f.description.slice(0, 100) : '—';
    console.log(`| ${getClassificationEmoji(cls)} \`${f.name}\` | \`${f.type}\` | ${getClassificationLabel(cls)} | ${desc} |`);
  }
}

async function main() {
  console.log('='.repeat(72));
  console.log('  Shopify Admin API Introspection — Product Schema Report');
  console.log(`  Store: ${STORE_URL}  |  API: ${API_VERSION}`);
  console.log('='.repeat(72));

  // Fetch full schema
  console.log('\n📡 Fetching full GraphQL schema...');
  const schema = await graphqlRequest(`query I { __schema { types { name kind description fields(includeDeprecated:false) { name description type { name kind ofType { name kind ofType { name kind ofType { name kind ofType { name kind } } } } } } } } }`, 'full schema');
  if (!schema) { console.error('❌ Failed.'); process.exit(1); }
  console.log('✅ Schema received.');

  // Types we care about
  const targetTypes = [
    'Product',
    'ProductVariant',
    'InventoryItem',
    'InventoryLevel',
    'SelectedOption',
    'Image',
    'MediaImage',
    'Metafield',
    'SEO',
    'ProductOption',
  ];

  console.log('\n🔍 Extracting fields...');
  const results = {};
  for (const tn of targetTypes) {
    results[tn] = getFieldsForType(schema, tn);
  }

  // Also look for extra connection/list-related types
  const connectionTypes = [
    'ProductVariantConnection', 'ProductVariantEdge',
    'MediaConnection', 'ImageConnection',
    'MetafieldConnection',
    'ProductOptionValue',
    'LinkedMetafield',
  ];
  for (const tn of connectionTypes) {
    const fields = getFieldsForType(schema, tn);
    if (fields.length > 0) results[tn] = fields;
  }

  // Metafield definitions
  console.log('\n📡 Fetching metafield definitions...');
  const mfProduct = await graphqlRequest(`query { metafieldDefinitions(ownerType: PRODUCT, first: 50) { nodes { id name key namespace type { name } description } } }`, 'metafieldDefinitions(PRODUCT)');
  const mfVariant = await graphqlRequest(`query { metafieldDefinitions(ownerType: PRODUCTVARIANT, first: 50) { nodes { id name key namespace type { name } description } } }`, 'metafieldDefinitions(PRODUCTVARIANT)');

  // ── Print Report ───────────────────────────────────────────────────
  console.log('\n' + '─'.repeat(72));
  console.log('📋  FIELD REPORT');
  console.log('─'.repeat(72));

  printTable('Product Fields', results['Product']);
  printTable('ProductVariant Fields', results['ProductVariant']);
  printTable('InventoryItem Fields', results['InventoryItem']);
  printTable('InventoryLevel Fields', results['InventoryLevel']);

  const imageFields = [...(results['Image'] || []), ...(results['MediaImage'] || [])];
  printTable('Image / MediaImage Fields', imageFields);

  // Image connection fields (edges/node pattern)
  const imageConnFields = [...(results['ImageConnection'] || []), ...(results['MediaConnection'] || [])];
  if (imageConnFields.length) printTable('Media/Image Connection Fields', imageConnFields);

  printTable('Metafield Fields', results['Metafield']);
  printTable('SelectedOption Fields', results['SelectedOption']);
  printTable('ProductOption Fields', results['ProductOption']);

  // Extra: ProductOptionValue
  printTable('ProductOptionValue Fields', results['ProductOptionValue']);

  printTable('SEO Fields', results['SEO']);

  // Metafield Definitions
  console.log('\n' + '─'.repeat(72));
  console.log('📋  CUSTOM METAFIELD DEFINITIONS');
  console.log('─'.repeat(72));

  console.log('\n### Product Metafield Definitions\n');
  if (mfProduct) {
    const nodes = mfProduct.metafieldDefinitions?.nodes || [];
    if (nodes.length > 0) {
      console.log('| Namespace | Key | Name | Type | Description |');
      console.log('|-----------|-----|------|------|-------------|');
      for (const mf of nodes) console.log(`| ${mf.namespace} | \`${mf.key}\` | ${mf.name} | ${mf.type?.name || '—'} | ${mf.description || '—'} |`);
    } else { console.log('_No custom metafield definitions found for Product._'); }
  }

  console.log('\n### ProductVariant Metafield Definitions\n');
  if (mfVariant) {
    const nodes = mfVariant.metafieldDefinitions?.nodes || [];
    if (nodes.length > 0) {
      console.log('| Namespace | Key | Name | Type | Description |');
      console.log('|-----------|-----|------|------|-------------|');
      for (const mf of nodes) console.log(`| ${mf.namespace} | \`${mf.key}\` | ${mf.name} | ${mf.type?.name || '—'} | ${mf.description || '—'} |`);
    } else { console.log('_No custom metafield definitions found for ProductVariant._'); }
  }

  console.log('\n\n' + '='.repeat(72));
  console.log('  REPORT COMPLETE');
  console.log('  Legend:  📄 = static/descriptive (good for embeddings)');
  console.log('           ⚡ = volatile/live (fetch on demand—don\'t embed)');
  console.log('           🔑 = identifier (used as join keys)');
  console.log('='.repeat(72));
}

main().catch(console.error);
