import type { Offering } from './model-availability';

// Side-by-side comparison of up to four registry models. Selection lives in
// repeated `compare` query parameters so a comparison can be shared as a link;
// API IDs are arbitrary strings and may contain commas.

export interface CompareFormatting {
  capabilityNames: Map<string, string>;
  modelTypes: Set<string>;
  nonTokenCapabilities: Set<string>;
  formatPrice(value: number): string;
  formatCount(value: number): string;
}

export interface CompareControls {
  toggleButton(model: Offering): HTMLButtonElement;
  reconcile(models: Offering[], loaded: boolean): void;
}

interface Cell { text: string; href?: string; lowest?: boolean }
interface Row { label: string; cell(model: Offering): Cell; optional?: boolean; lowestOf?(model: Offering): number | undefined }

const maxCompared = 4;
const notPublished: Cell = { text: 'Not published' };
const notApplicable: Cell = { text: 'Not applicable' };
const notListed: Cell = { text: 'Not listed' };

function displayName(model: Offering): string {
  return model.model_name ?? model.name;
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, text = '', className = ''): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function initCompare(format: CompareFormatting): CompareControls {
  const panel = document.querySelector<HTMLElement>('#compare-panel');
  const heading = document.querySelector<HTMLElement>('#compare-heading');
  const table = document.querySelector<HTMLTableElement>('#compare-table');
  const closeButton = document.querySelector<HTMLButtonElement>('#compare-close');
  const tray = document.querySelector<HTMLElement>('#compare-tray');
  const trayCount = document.querySelector<HTMLElement>('#compare-count');
  const trayChips = document.querySelector<HTMLElement>('#compare-chips');
  const openButton = document.querySelector<HTMLButtonElement>('#compare-open');
  const clearButton = document.querySelector<HTMLButtonElement>('#compare-clear');
  const statusNode = document.querySelector<HTMLElement>('#compare-status');
  let selected = [...new Set(new URLSearchParams(window.location.search).getAll('compare'))].slice(0, maxCompared);
  let models: Offering[] = [];
  let loaded = false;
  let open = false;
  let firstLoad = true;

  function isEmbeddings(model: Offering): boolean {
    return model.capabilities.includes('text-embedding');
  }

  function isNonToken(model: Offering): boolean {
    return model.capabilities.some(capability => format.nonTokenCapabilities.has(capability));
  }

  function names(values: string[]): string {
    return values.map(value => format.capabilityNames.get(value) ?? value).join(', ');
  }

  function tokenPrice(model: Offering, side: 'input' | 'output'): Cell {
    if (side === 'output' && isEmbeddings(model)) return notApplicable;
    if (model.pricing === undefined) return model.unit_prices === undefined ? notPublished : { text: 'See other pricing' };
    return { text: `${model.pricing.basis === 'starting_at' ? 'from ' : ''}${format.formatPrice(model.pricing[side])}` };
  }

  // A lowest-price tag is only honest when every compared token price is a
  // standard rate; "starting at" rates and missing prices are not comparable.
  function standardRate(side: 'input' | 'output') {
    return (model: Offering): number | undefined => {
      if (model.pricing === undefined || model.pricing.basis !== 'standard') return undefined;
      if (side === 'output' && isEmbeddings(model)) return undefined;
      return model.pricing[side];
    };
  }

  const rows: Row[] = [
    { label: 'Model type', cell: model => {
      const types = model.capabilities.filter(capability => format.modelTypes.has(capability));
      return types.length === 0 ? notPublished : { text: names(types) };
    } },
    { label: 'Capabilities', cell: model => {
      if (model.capabilities.length === 0) return notPublished;
      const features = model.capabilities.filter(capability => !format.modelTypes.has(capability));
      return features.length === 0 ? { text: 'None listed' } : { text: names(features) };
    } },
    { label: 'Context or input limit', cell: model => {
      if (model.context_length === null) return isNonToken(model) ? notApplicable : notPublished;
      return { text: `${format.formatCount(model.context_length)} tokens${isEmbeddings(model) ? ' per input' : ''}` };
    } },
    { label: 'Input price (USD per million tokens)', cell: model => tokenPrice(model, 'input'), lowestOf: standardRate('input') },
    { label: 'Output price (USD per million tokens)', cell: model => tokenPrice(model, 'output'), lowestOf: standardRate('output') },
    { label: 'Other pricing', optional: true, cell: model => model.pricing === undefined && model.unit_prices !== undefined
      ? { text: model.unit_prices.map(rate => `${format.formatPrice(rate.price)} per ${rate.unit}`).join(' + ') }
      : notListed },
    { label: 'Size', optional: true, cell: model => {
      const size = model.specifications?.size;
      return size ? { text: `${size.label} (${size.basis === 'checkpoint' ? 'checkpoint parameter count' : 'advertised size'})` } : notListed;
    } },
    { label: 'Weights', optional: true, cell: model => {
      const weights = model.specifications?.weights;
      if (!weights) return notListed;
      return { text: weights.available ? 'Open weights' : 'Weights not published', href: weights.source_url };
    } },
    { label: 'License', optional: true, cell: model => {
      const license = model.specifications?.license;
      return license ? { text: license.name, href: license.url } : notListed;
    } },
    { label: 'Architecture', optional: true, cell: model => {
      const architecture = model.specifications?.architecture;
      return architecture ? { text: architecture.name } : notListed;
    } },
    { label: 'Reference', optional: true, cell: model => {
      const url = model.specifications?.model_url;
      return url ? { text: 'Model card', href: url } : notListed;
    } },
    { label: 'Specifications checked', optional: true, cell: model => {
      const checkedAt = model.specifications?.checked_at;
      return checkedAt ? { text: checkedAt.slice(0, 10) } : notListed;
    } },
  ];

  function announce(message: string): void {
    if (statusNode) statusNode.textContent = message;
  }

  function writeUrl(): void {
    const url = new URL(window.location.href);
    url.searchParams.delete('compare');
    for (const id of selected) url.searchParams.append('compare', id);
    window.history.replaceState(window.history.state, '', url);
  }

  function selectedModels(): Offering[] {
    return selected.flatMap(id => models.filter(model => model.id === id));
  }

  function labelFor(id: string): string {
    const model = models.find(candidate => candidate.id === id);
    return model ? displayName(model) : id;
  }

  function toggle(id: string): void {
    if (selected.includes(id)) {
      selected = selected.filter(value => value !== id);
      announce(`Removed ${labelFor(id)} from comparison. ${selected.length} of ${maxCompared} selected.`);
    } else if (selected.length >= maxCompared) {
      announce(`You can compare up to ${maxCompared} models. Remove one to add another.`);
      return;
    } else {
      selected = [...selected, id];
      announce(`Added ${labelFor(id)} to comparison. ${selected.length} of ${maxCompared} selected.`);
    }
    writeUrl();
    if (open && selected.length < 2) {
      closePanel();
      document.querySelector<HTMLElement>('#all-models-heading')?.focus({ preventScroll: true });
    }
    sync();
  }

  function renderTray(): void {
    if (!tray || !trayCount || !trayChips || !openButton) return;
    tray.hidden = !loaded || selected.length === 0;
    trayCount.textContent = `${selected.length} of ${maxCompared} selected`;
    trayChips.replaceChildren(...selected.map(id => {
      const chip = element('button', '', 'compare-chip');
      chip.type = 'button';
      chip.setAttribute('aria-label', `Remove ${labelFor(id)} (${id}) from comparison`);
      chip.append(element('span', labelFor(id)), element('span', '×', 'compare-chip-x'));
      chip.querySelector('.compare-chip-x')?.setAttribute('aria-hidden', 'true');
      chip.addEventListener('click', () => {
        toggle(id);
        (trayChips.querySelector<HTMLElement>('button') ?? openButton).focus();
      });
      return chip;
    }));
    openButton.disabled = selected.length < 2;
    openButton.textContent = selected.length < 2 ? 'Select 2 to compare' : `Compare ${selected.length} models`;
  }

  function renderTable(): void {
    if (!table) return;
    const compared = selectedModels();
    const head = element('thead');
    const headRow = element('tr');
    const corner = element('th', 'Attribute');
    corner.scope = 'col';
    headRow.append(corner);
    for (const model of compared) {
      const th = element('th');
      th.scope = 'col';
      const remove = element('button', 'Remove', 'compare-remove');
      remove.type = 'button';
      remove.setAttribute('aria-label', `Remove ${displayName(model)} (${model.id}) from comparison`);
      remove.addEventListener('click', () => {
        toggle(model.id);
        if (open) heading?.focus({ preventScroll: true });
      });
      const stack = element('div', '', 'compare-col-head');
      stack.append(element('span', displayName(model), 'compare-name'), element('code', model.id), remove);
      th.append(stack);
      headRow.append(th);
    }
    head.append(headRow);
    const body = element('tbody');
    for (const row of rows) {
      const cells = compared.map(model => row.cell(model));
      if (row.optional && cells.every(cell => cell === notListed)) continue;
      if (row.lowestOf) {
        const rates = compared.map(model => row.lowestOf?.(model));
        const priced = compared.filter(model => model.pricing !== undefined).length;
        const known = rates.filter(rate => rate !== undefined);
        const lowest = Math.min(...known);
        if (known.length >= 2 && known.length === priced && known.filter(rate => rate === lowest).length === 1) {
          rates.forEach((rate, index) => {
            const cell = cells[index];
            if (rate === lowest && cell) cells[index] = { ...cell, lowest: true };
          });
        }
      }
      const tr = element('tr');
      if (new Set(cells.map(cell => cell.text)).size > 1) tr.dataset.differs = 'true';
      const th = element('th', row.label);
      th.scope = 'row';
      tr.append(th);
      for (const cell of cells) {
        const td = element('td');
        if (cell.href) {
          const link = element('a', cell.text);
          link.href = cell.href;
          td.append(link);
        } else td.textContent = cell.text;
        if (cell.lowest) td.append(' ', element('span', 'Lowest', 'compare-lowest'));
        tr.append(td);
      }
      body.append(tr);
    }
    table.replaceChildren(element('caption', `Comparing ${compared.map(displayName).join(', ')}`, 'sr-only'), head, body);
  }

  function sync(): void {
    const full = selected.length >= maxCompared;
    for (const button of document.querySelectorAll<HTMLButtonElement>('[data-compare-id]')) {
      const pressed = selected.includes(button.dataset.compareId ?? '');
      button.setAttribute('aria-pressed', String(pressed));
      button.textContent = pressed ? '✓ Comparing' : 'Compare';
      if (!pressed && full) button.setAttribute('aria-disabled', 'true');
      else button.removeAttribute('aria-disabled');
    }
    renderTray();
    if (open) renderTable();
  }

  function openPanel(moveFocus: boolean): void {
    if (!panel || selected.length < 2) return;
    open = true;
    renderTable();
    panel.hidden = false;
    if (moveFocus) {
      heading?.focus({ preventScroll: true });
      heading?.scrollIntoView({ block: 'start' });
    }
  }

  function closePanel(): void {
    open = false;
    if (panel) panel.hidden = true;
  }

  openButton?.addEventListener('click', () => openPanel(true));
  closeButton?.addEventListener('click', () => {
    closePanel();
    openButton?.focus();
  });
  clearButton?.addEventListener('click', () => {
    selected = [];
    writeUrl();
    closePanel();
    announce('Cleared the comparison.');
    sync();
    document.querySelector<HTMLElement>('#all-models-heading')?.focus({ preventScroll: true });
  });

  return {
    toggleButton(model) {
      const button = element('button', 'Compare', 'compare-toggle');
      button.type = 'button';
      button.dataset.compareId = model.id;
      button.setAttribute('aria-label', `Compare ${displayName(model)} (${model.id})`);
      button.setAttribute('aria-pressed', String(selected.includes(model.id)));
      button.addEventListener('click', () => toggle(model.id));
      return button;
    },
    reconcile(next, ok) {
      if (!ok) {
        // Keep the selection and URL so a retry restores a shared comparison.
        loaded = false;
        if (panel) panel.hidden = true;
        renderTray();
        return;
      }
      models = next;
      loaded = true;
      const available = new Set(next.map(model => model.id));
      const missing = selected.filter(id => !available.has(id));
      if (missing.length > 0) {
        selected = selected.filter(id => available.has(id));
        writeUrl();
        announce(`${missing.join(', ')} ${missing.length === 1 ? 'is' : 'are'} no longer in the catalog and ${missing.length === 1 ? 'was' : 'were'} removed from comparison.`);
      }
      if (firstLoad && selected.length >= 2) openPanel(false);
      else if (open && selected.length < 2) closePanel();
      else if (open && panel) panel.hidden = false;
      firstLoad = false;
      sync();
    },
  };
}
