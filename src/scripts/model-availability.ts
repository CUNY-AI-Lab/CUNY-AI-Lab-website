import * as z from 'zod/mini';
import { initCompare } from './model-compare';

const catalogUrl = 'https://tools.ailab.gc.cuny.edu/v1/catalog';
const price = z.number().check(z.nonnegative());
const pricingSchema = z.object({
  currency: z.literal('USD'),
  unit: z.literal('million_tokens'),
  input: price,
  output: price,
  basis: z.enum(['standard', 'starting_at']),
});
const metadataText = z.string().check(z.minLength(1), z.maxLength(512), z.refine(value => value.trim() === value && !Array.from(value).some(character => character < ' ' || character === '\u007f')));
const unitPriceSchema = z.object({ currency: z.literal('USD'), price, unit: metadataText });
const sourceUrl = z.string().check(z.url(), z.refine(value => {
  if (!URL.canParse(value) || value.trim() !== value || Array.from(value).some(character => character < ' ' || character === '\u007f')) return false;
  const url = new URL(value);
  return url.protocol === 'https:' && url.username === '' && url.password === '';
}));
const specificationsSchema = z.object({
  checked_at: z.iso.datetime({ offset: true }),
  model_url: z.catch(z.optional(sourceUrl), undefined),
  weights: z.catch(z.optional(z.object({ available: z.boolean(), source_url: sourceUrl })), undefined),
  license: z.catch(z.optional(z.object({ name: metadataText, url: sourceUrl, source_url: sourceUrl })), undefined),
  architecture: z.catch(z.optional(z.object({ name: metadataText, source_url: sourceUrl })), undefined),
  size: z.catch(z.optional(z.object({ label: metadataText, basis: z.enum(['advertised', 'checkpoint']), source_url: sourceUrl })), undefined),
});
type Specifications = z.infer<typeof specificationsSchema>;
const recommendationOrder = z.number().check(z.refine(value => Number.isSafeInteger(value) && value > 0));
const offeringSchema = z.object({
  id: z.string().check(z.minLength(1), z.maxLength(512)),
  name: z.string().check(z.minLength(1)),
  model_name: z.catch(z.optional(metadataText), undefined),
  specifications: z.catch(z.optional(specificationsSchema), undefined),
  recommended: z.catch(z.optional(z.boolean()), undefined),
  tier: z.catch(z.optional(z.enum(['recommended', 'advanced'])), undefined),
  order: z.catch(z.optional(recommendationOrder), undefined),
  capabilities: z.array(z.string()),
  context_length: z.nullable(z.int().check(z.positive())),
  pricing: z.catch(z.optional(pricingSchema), undefined),
  unit_prices: z.catch(z.optional(z.array(unitPriceSchema).check(z.minLength(1))), undefined),
});
const catalogSchema = z.object({ object: z.literal('list'), data: z.array(z.unknown()) });
export type Offering = z.infer<typeof offeringSchema>;
const capabilityNames = new Map([
  ['text-generation', 'Text generation'],
  ['decision', 'Decisions'],
  ['automatic-speech-recognition', 'Speech recognition'],
  ['text-to-speech', 'Speech generation'],
  ['text-to-image', 'Image generation'],
  ['text-embedding', 'Embeddings'],
  ['vision', 'Image input'],
  ['function-calling', 'Function calling'],
  ['structured-output', 'Structured output'],
  ['reasoning', 'Reasoning'],
]);
// Gateway gives each model one of these capabilities to say what kind of
// request it takes. They fill the Model type filter; the other capabilities
// fill the Capability filter.
const modelTypes = new Set(['text-generation', 'decision', 'automatic-speech-recognition', 'text-to-speech', 'text-to-image', 'text-embedding']);
const dollars = new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 6,
});
const integers = new Intl.NumberFormat('en-US');
const list = document.querySelector<HTMLElement>('#models-list');
const featuredSection = document.querySelector<HTMLElement>('#featured-models');
const featuredList = document.querySelector<HTMLElement>('#featured-list');
const status = document.querySelector<HTMLElement>('#catalog-status');
const refresh = document.querySelector<HTMLButtonElement>('#refresh-catalog');
const search = document.querySelector<HTMLInputElement>('#model-search');
const typeFilter = document.querySelector<HTMLSelectElement>('#type-filter');
const capabilityFilter = document.querySelector<HTMLSelectElement>('#capability-filter');
const count = document.querySelector<HTMLElement>('#results-count');
const empty = document.querySelector<HTMLElement>('#empty-state');
let models: Offering[] = [];
let loaded = false;
const modelsPerPage = 12;
let modelPage = 1;
// The page ships placeholder cards so it has its final shape while the
// catalog loads. Keep them to show again when a refresh has nothing to keep.
const featuredPlaceholders = Array.from(featuredList?.children ?? []);
const registryPlaceholders = Array.from(list?.children ?? []);
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

function setBusy(busy: boolean): void {
  for (const node of [featuredList, list]) node?.setAttribute('aria-busy', String(busy));
}

function showPlaceholders(): void {
  loaded = false;
  featuredList?.replaceChildren(...featuredPlaceholders);
  list?.replaceChildren(...registryPlaceholders);
  if (featuredSection) featuredSection.hidden = false;
  updatePagination(1, 0, modelsPerPage);
  if (count) count.textContent = '';
}

function reveal(): void {
  if (reducedMotion.matches) return;
  for (const node of [featuredSection, list]) {
    if (node && !node.hidden) node.animate([{ opacity: 0.4 }, { opacity: 1 }], { duration: 250, easing: 'ease-out' });
  }
}

function updatePagination(page: number, total: number, pageSize: number): void {
  const pages = Math.ceil(total / pageSize);
  for (const nav of document.querySelectorAll<HTMLElement>('[data-pagination="all"]')) {
    nav.hidden = pages <= 1;
    const pageStatus = nav.querySelector<HTMLElement>('[data-page-status]');
    if (pageStatus) pageStatus.textContent = total === 0 ? '' : `Page ${page} of ${pages} · ${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total} models`;
    for (const button of nav.querySelectorAll<HTMLButtonElement>('[data-page-step]')) {
      button.disabled = button.dataset.pageStep === '-1' ? page <= 1 : page >= pages;
    }
  }
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, text: string, className = ''): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

const iconPaths = new Map([
  ['vision', 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0'],
  ['reasoning', 'M9 18h6 M9 21h6 M8 14a6 6 0 1 1 8 0c-1 1-1 2-1 3H9c0-1 0-2-1-3'],
  ['function-calling', 'M14 6a5 5 0 0 0-6 6L3 17a3 3 0 0 0 4 4l5-5a5 5 0 0 0 6-6l-3 3-4-4 3-3Z'],
  ['structured-output', 'M8 3H5v6l-2 3 2 3v6h3 M16 3h3v6l2 3-2 3v6h-3 M10 9h4 M10 15h4'],
  ['text-generation', 'M4 4h16v12H8l-4 4V4Z M8 8h8 M8 12h5'],
  ['decision', 'M3 7l2 2 4-4 M3 17l2 2 4-4 M13 6h8 M13 12h8 M13 18h8'],
  ['automatic-speech-recognition', 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0V5Z M5 10v2a7 7 0 0 0 14 0v-2 M12 19v3 M8 22h8'],
  ['text-to-speech', 'M11 5 6 9H2v6h4l5 4V5Z M15.5 8.5a5 5 0 0 1 0 7 M19 5a10 10 0 0 1 0 14'],
  ['text-to-image', 'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z M11 9a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M21 15l-5-5L5 21'],
  ['text-embedding', 'M4 4v16h16 M8 16 18 6 M12 6h6v6'],
  ['long-context', 'M6 3h9l4 4v14H6V3Z M14 3v5h5 M9 12h7 M9 16h7'],
  ['open-weights', 'M7 11V7a5 5 0 0 1 9-3 M5 11h14v10H5V11Z M12 15v3'],
]);

function badge(label: string, icon: string, className = 'capability'): HTMLElement {
  const node = element('span', '', className);
  const pathData = iconPaths.get(icon);
  if (pathData) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.7');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', pathData);
    svg.append(path);
    node.append(svg);
  }
  node.append(document.createTextNode(label));
  return node;
}

function modelSummary(model: Offering): HTMLElement {
  const summary = element('div', '', 'model-summary');
  const highlights = element('div', '', 'model-highlights');
  const details = element('details', '', 'model-details');
  details.append(element('summary', 'Details and sources'));
  const references = element('div', '', 'model-evidence');
  const dates = new Set<string>();
  const specs = model.specifications;
  function sourced<K extends keyof Omit<Specifications, 'checked_at'>>(key: K): { value: NonNullable<Specifications[K]>; checkedAt: string } | undefined {
    const value = specs?.[key];
    return specs && value !== undefined ? { value, checkedAt: specs.checked_at } : undefined;
  }
  function fact(field: string, label: string, sourceUrl: string, checkedAt: string): void {
    const row = element('div', '', 'model-references');
    row.append(element('span', field, 'evidence-label'));
    const link = element('a', label);
    link.href = sourceUrl;
    link.setAttribute('aria-label', field === 'License' ? `Source for ${label}` : label);
    row.append(link, element('span', `Checked ${checkedAt.slice(0, 10)}`, 'specification-date'));
    references.append(row);
    dates.add(checkedAt.slice(0, 10));
  }
  function highlight(label: string, className: string, url?: string): void {
    const item = element('span', '', `model-highlight ${className}`);
    if (url) {
      const link = element('a', label);
      link.href = url;
      item.append(link);
    } else item.textContent = label;
    highlights.append(item);
  }
  const size = sourced('size');
  if (size) {
    highlight(size.value.label, 'model-size');
    fact('Size', `${size.value.label} · ${size.value.basis === 'checkpoint' ? 'Checkpoint parameter count' : 'Advertised size'}`, size.value.source_url, size.checkedAt);
  }
  const weights = sourced('weights');
  if (weights) {
    const label = weights.value.available ? 'Open weights' : 'Weights not published';
    highlight(label, weights.value.available ? 'model-open' : 'model-closed', weights.value.source_url);
    fact('Weights', label, weights.value.source_url, weights.checkedAt);
  }
  const license = sourced('license');
  if (license) {
    highlight(license.value.name, 'model-license', license.value.url);
    fact('License', license.value.name, license.value.source_url, license.checkedAt);
  }
  const architecture = sourced('architecture');
  if (architecture) fact('Architecture', architecture.value.name, architecture.value.source_url, architecture.checkedAt);
  const modelUrl = sourced('model_url');
  if (modelUrl) fact('Reference', 'Model card', modelUrl.value, modelUrl.checkedAt);
  if (references.childElementCount === 0) {
    summary.append(element('p', 'Specifications not published', 'specification-date'));
  } else {
    if (dates.size === 1) references.append(element('p', `Checked ${Array.from(dates)[0]}`, 'specification-date evidence-date'));
    details.append(references);
    summary.append(highlights, details);
  }
  return summary;
}

function formatPrice(value: number): string {
  return value > 0 && value < 0.000001
    ? `$${value.toLocaleString('en-US', { maximumSignificantDigits: 21, useGrouping: false })}`
    : dollars.format(value);
}

function apiIdentity(offering: Offering): HTMLElement {
  const api = element('div', '', 'identity');
  const code = element('code', offering.id);
  const copy = element('button', 'Copy API ID');
  copy.type = 'button';
  copy.setAttribute('aria-label', `Copy API ID ${offering.id}`);
  const result = element('span', '', 'copy-result');
  result.setAttribute('role', 'status');
  result.setAttribute('aria-label', `Copy result for ${offering.id}`);
  copy.addEventListener('click', async () => {
    try {
      if (!('clipboard' in navigator)) throw new Error('clipboard_unavailable');
      await navigator.clipboard.writeText(offering.id);
      result.textContent = 'Copied';
    } catch {
      result.textContent = 'Couldn’t copy. Select the API ID to copy it manually.';
    }
  });
  api.append(code, copy, result);
  return api;
}

// Speech and image models are priced per audio minute or image tile, not per
// token, and have no text context window to report.
const nonTokenCapabilities = new Set(['automatic-speech-recognition', 'text-to-speech', 'text-to-image']);

// Embeddings models return vectors rather than generated text, so they bill
// input tokens only, and their token limit applies to each input.
function isEmbeddings(offering: Offering): boolean {
  return offering.capabilities.includes('text-embedding');
}

function tokenRates(offering: Offering, pricing: NonNullable<Offering['pricing']>): HTMLElement[] {
  const prefix = pricing.basis === 'starting_at' ? 'from ' : '';
  const input = figure(`Input ${prefix}`, formatPrice(pricing.input));
  return isEmbeddings(offering) ? [input] : [input, figure(`Output ${prefix}`, formatPrice(pricing.output))];
}

function offeringRow(offering: Offering): HTMLElement {
  const row = element('div', '', 'model-facts');
  const nonToken = offering.capabilities.some(capability => nonTokenCapabilities.has(capability));
  const specs = offering.context_length === null && nonToken
    ? element('div', '', 'spec')
    : figure(isEmbeddings(offering) ? 'Input limit' : 'Context limit', offering.context_length === null ? 'Not published' : `${integers.format(offering.context_length)} tokens`);
  const capabilities = element('div', '', 'capabilities');
  for (const capability of offering.capabilities) capabilities.append(badge(capabilityNames.get(capability) ?? capability, capability));
  if (offering.capabilities.length === 0) capabilities.append(element('span', 'Capabilities not published', 'spec-value'));
  if (offering.context_length !== null && offering.context_length >= 100_000) capabilities.append(badge('Long context', 'long-context'));

  const prices = element('div', '', 'offering-prices');
  if (offering.pricing === undefined) {
    if (offering.unit_prices !== undefined) {
      prices.append(figure('Price', offering.unit_prices.map(rate => `${formatPrice(rate.price)} per ${rate.unit}`).join(' + ')));
    } else {
      prices.append(nonToken ? figure('Pricing', 'Price not published') : figure('USD / million tokens', 'Token prices not published'));
    }
  } else {
    prices.append(...tokenRates(offering, offering.pricing), element('p', 'USD per million tokens', 'spec-unit price-unit'));
  }
  row.append(specs, prices, capabilities);
  return row;
}

function figure(label: string, value: string): HTMLElement {
  const node = element('div', '', 'spec');
  node.append(element('p', label.trim(), 'spec-label'), document.createTextNode(' '));
  const line = element('p', '', 'spec-value');
  line.append(element('strong', value));
  node.append(line);
  return node;
}

const compare = initCompare({
  capabilityNames, modelTypes, nonTokenCapabilities, formatPrice, formatCount: value => integers.format(value),
});

function modelCard(model: Offering, placement: 'registry' | 'featured' = 'registry'): HTMLElement {
  const card = element('article', '', placement === 'featured' ? 'model-card featured-card' : 'model-card');
  card.id = `${placement === 'featured' ? 'featured-model' : 'model'}-${model.id}`;
  const head = element('div', '', 'model-card-head');
  head.append(element('h2', model.model_name ?? model.name), compare.toggleButton(model));
  card.append(head);
  card.append(apiIdentity(model), modelSummary(model), offeringRow(model));
  return card;
}

function featuredCards(): HTMLElement[] {
  return models
    .filter(model => model.recommended === true && model.tier === 'recommended' && model.order !== undefined)
    .toSorted((a, b) => (a.order ?? Number.MAX_SAFE_INTEGER) - (b.order ?? Number.MAX_SAFE_INTEGER) || a.id.localeCompare(b.id))
    .map(model => modelCard(model, 'featured'));
}

function applyFilters(): void {
  if (!list || !count || !empty || !loaded) return;
  const query = search?.value.trim().toLocaleLowerCase() ?? '';
  const type = typeFilter?.value ?? '';
  const capability = capabilityFilter?.value ?? '';
  const filtering = query !== '' || type !== '' || capability !== '';
  if (featuredSection) featuredSection.hidden = filtering || (featuredList?.childElementCount ?? 0) === 0;
  const matchingCards: HTMLElement[] = [];
  for (const [index, card] of Array.from(list.children).entries()) {
    const model = models[index];
    if (!model || !(card instanceof HTMLElement)) continue;
    const haystack = [model.model_name ?? model.name, model.id, ...model.capabilities, ...model.capabilities.map(capability => capabilityNames.get(capability) ?? capability)].join(' ').toLocaleLowerCase();
    const matches = haystack.includes(query)
      && (type === '' || model.capabilities.includes(type))
      && (capability === '' || model.capabilities.includes(capability));
    card.hidden = !matches;
    if (matches) matchingCards.push(card);
  }
  const visibleModels = matchingCards.length;
  modelPage = Math.min(modelPage, Math.max(1, Math.ceil(visibleModels / modelsPerPage)));
  matchingCards.forEach((card, index) => {
    card.hidden = index < (modelPage - 1) * modelsPerPage || index >= modelPage * modelsPerPage;
  });
  updatePagination(modelPage, visibleModels, modelsPerPage);
  count.textContent = `${visibleModels} model${visibleModels === 1 ? '' : 's'}`;
  empty.hidden = visibleModels > 0;
  empty.textContent = models.length === 0 ? 'The Gateway catalog currently contains no models.' : 'No models match your filters. Clear filters to see all models.';
}

function populateFilter(select: HTMLSelectElement | null, values: string[], names: Map<string, string>, all: string): void {
  if (!select) return;
  const previous = select.value;
  const options = [new Option(all, ''), ...values.sort((a, b) => (names.get(a) ?? a).localeCompare(names.get(b) ?? b)).map(value => new Option(names.get(value) ?? value, value))];
  select.replaceChildren(...options);
  select.value = values.includes(previous) ? previous : '';
}

async function refreshCatalog(): Promise<void> {
  if (!refresh || !status || !list || !empty || !count || refresh.disabled) return;
  refresh.disabled = true;
  // Leave loaded results in place, dimmed, until the new catalog replaces them.
  if (models.length === 0) showPlaceholders();
  setBusy(true);
  empty.hidden = true;
  status.textContent = 'Loading the live catalog…';
  try {
    const response = await fetch(catalogUrl, {
      credentials: 'omit', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(10_000),
    });
    if (!response.ok) throw new Error('catalog_unavailable');
    const catalog = catalogSchema.parse(await response.json());
    const parsed = catalog.data.map(entry => offeringSchema.safeParse(entry));
    const valid = parsed.flatMap(result => result.success ? [result.data] : []);
    const idCounts = new Map<string, number>();
    for (const offering of valid) idCounts.set(offering.id, (idCounts.get(offering.id) ?? 0) + 1);
    const unambiguous = valid.filter(offering => idCounts.get(offering.id) === 1);
    const omitted = catalog.data.length - unambiguous.length;
    if (catalog.data.length > 0 && unambiguous.length === 0) throw new Error('catalog_has_no_usable_rows');
    models = unambiguous.toSorted((a, b) => (a.model_name ?? a.name).localeCompare(b.model_name ?? b.name) || a.id.localeCompare(b.id));
    modelPage = 1;
    const capabilities = [...new Set(models.flatMap(model => model.capabilities))];
    populateFilter(typeFilter, capabilities.filter(value => modelTypes.has(value)), capabilityNames, 'All model types');
    populateFilter(capabilityFilter, capabilities.filter(value => !modelTypes.has(value)), capabilityNames, 'All capabilities');
    list.replaceChildren(...models.map(model => modelCard(model)));
    featuredList?.replaceChildren(...featuredCards());
    loaded = true;
    applyFilters();
    compare.reconcile(models, true);
    reveal();
    const checkedAt = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date());
    const omittedMessage = omitted === 0 ? '' : ` ${omitted} invalid or ambiguous ${omitted === 1 ? 'entry was' : 'entries were'} omitted.`;
    status.textContent = `Catalog checked at ${checkedAt}.${omittedMessage} Availability and prices can change.`;
  } catch {
    loaded = false;
    models = [];
    compare.reconcile([], false);
    modelPage = 1;
    updatePagination(modelPage, 0, modelsPerPage);
    list.replaceChildren();
    featuredList?.replaceChildren();
    if (featuredSection) featuredSection.hidden = true;
    count.textContent = '';
    empty.hidden = false;
    empty.textContent = 'The live catalog is unavailable. Refresh catalog to try again.';
    status.textContent = 'Couldn’t load the Gateway catalog. Availability and prices are unknown.';
  } finally {
    setBusy(false);
    refresh.disabled = false;
  }
}

function resetFiltersPage(): void {
  modelPage = 1;
  applyFilters();
}

for (const nav of document.querySelectorAll<HTMLElement>('[data-pagination="all"]')) {
  for (const button of nav.querySelectorAll<HTMLButtonElement>('[data-page-step]')) {
    button.addEventListener('click', () => {
      if (!loaded || button.disabled) return;
      const step = button.dataset.pageStep === '-1' ? -1 : 1;
      modelPage = Math.max(1, modelPage + step);
      applyFilters();
      const heading = document.querySelector<HTMLElement>('#all-models-heading');
      heading?.focus({ preventScroll: true });
      heading?.scrollIntoView({ block: 'start' });
    });
  }
}

search?.addEventListener('input', resetFiltersPage);
typeFilter?.addEventListener('change', resetFiltersPage);
capabilityFilter?.addEventListener('change', resetFiltersPage);
document.querySelector('#clear-filters')?.addEventListener('click', () => {
  if (search) search.value = '';
  if (typeFilter) typeFilter.value = '';
  if (capabilityFilter) capabilityFilter.value = '';
  resetFiltersPage();
});
refresh?.addEventListener('click', () => void refreshCatalog());
void refreshCatalog();
