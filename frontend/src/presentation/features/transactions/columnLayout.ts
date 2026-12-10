/**
 * Configuração de colunas do Extrato.
 *
 * Manipulação é só de visualização: nada aqui altera dado ou o que a API
 * devolve. A preferência fica no dispositivo (localStorage) porque não é dado
 * pessoal — não trafega, não identifica ninguém, então não há cookie nem
 * necessidade de consentimento.
 */

export type ColumnKey =
  | 'date'
  | 'type'
  | 'description'
  | 'category'
  | 'account'
  | 'payment'
  | 'amount'
  | 'status'
  | 'actions';

export interface ColumnDef {
  key: ColumnKey;
  label: string;
  /** Coluna que identifica a linha e por isso não pode ser ocultada. */
  required?: boolean;
}

export const COLUMN_DEFS: ColumnDef[] = [
  { key: 'date', label: 'Data', required: true },
  { key: 'type', label: 'Tipo' },
  { key: 'description', label: 'Descrição' },
  { key: 'category', label: 'Categoria' },
  { key: 'account', label: 'Conta' },
  { key: 'payment', label: 'Forma' },
  { key: 'amount', label: 'Valor' },
  { key: 'status', label: 'Status' },
  { key: 'actions', label: 'Ações' },
];

export interface ColumnLayout {
  /** Ordem de todas as colunas conhecidas. */
  order: ColumnKey[];
  hidden: ColumnKey[];
}

const STORAGE_KEY = 'finscope.extrato.columns.v1';

const REQUIRED_KEYS = COLUMN_DEFS.filter((column) => column.required).map((column) => column.key);

const isColumnKey = (value: unknown): value is ColumnKey =>
  typeof value === 'string' && COLUMN_DEFS.some((column) => column.key === value);

/** Layout padrão (ordem de fábrica, tudo visível). */
export const defaultLayout = (): ColumnLayout => ({
  order: COLUMN_DEFS.map((column) => column.key),
  hidden: [],
});

/**
 * Sanitiza um layout vindo do storage.
 *
 * Chaves desconhecidas (versão antiga) são descartadas e chaves novas entram no
 * fim — assim uma coluna adicionada no futuro não some para quem já tem
 * preferência salva.
 */
export const normalizeLayout = (value: unknown): ColumnLayout => {
  const base = defaultLayout();
  if (!value || typeof value !== 'object') return base;

  const candidate = value as Partial<ColumnLayout>;
  const savedOrder = Array.isArray(candidate.order) ? candidate.order.filter(isColumnKey) : [];

  const order = [...new Set(savedOrder)];
  for (const key of base.order) {
    if (!order.includes(key)) order.push(key);
  }

  const savedHidden = Array.isArray(candidate.hidden) ? candidate.hidden.filter(isColumnKey) : [];
  return {
    order,
    hidden: savedHidden.filter((key) => !REQUIRED_KEYS.includes(key)),
  };
};

export const loadLayout = (): ColumnLayout => {
  if (typeof window === 'undefined') return defaultLayout();
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? normalizeLayout(JSON.parse(raw)) : defaultLayout();
  } catch {
    // Storage bloqueado (modo privado, política do navegador): segue o padrão.
    return defaultLayout();
  }
};

export const saveLayout = (layout: ColumnLayout): void => {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(layout));
  } catch {
    // Sem persistência: a manipulação continua valendo na sessão atual.
  }
};

/** Move `source` para a posição de `target` (usado pelo arraste no cabeçalho). */
export const moveBefore = (
  order: ColumnKey[],
  source: ColumnKey,
  target: ColumnKey
): ColumnKey[] => {
  if (source === target) return order;
  const next = order.filter((key) => key !== source);
  const targetIndex = next.indexOf(target);
  if (targetIndex === -1) return order;
  next.splice(targetIndex, 0, source);
  return next;
};

/** Move uma coluna `delta` posições (usado pelos botões, que funcionam em touch). */
export const moveBy = (
  order: ColumnKey[],
  key: ColumnKey,
  delta: number
): ColumnKey[] => {
  const index = order.indexOf(key);
  if (index === -1) return order;
  const nextIndex = Math.min(order.length - 1, Math.max(0, index + delta));
  if (nextIndex === index) return order;
  const next = [...order];
  next.splice(index, 1);
  next.splice(nextIndex, 0, key);
  return next;
};

/** Colunas efetivamente exibidas, na ordem escolhida. */
export const visibleColumns = (layout: ColumnLayout): ColumnKey[] =>
  layout.order.filter((key) => !layout.hidden.includes(key));

export const isRequired = (key: ColumnKey): boolean => REQUIRED_KEYS.includes(key);
