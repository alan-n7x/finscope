import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Transaction } from '../../../domain/entities/Transaction';
import { Badge } from '../../components/ui/Badge';
import { Search, Pencil, ArrowUp, ArrowDown, ArrowUpDown, Filter, X, Download } from 'lucide-react';
import { currentPeriod } from '../../shared/period';
import { ApiReportRepository } from '../../../infrastructure/repositories/ApiReportRepository';
import { ColumnsMenu } from './ColumnsMenu';
import { useColumnLayout } from './useColumnLayout';
import { COLUMN_DEFS, isRequired, type ColumnKey } from './columnLayout';
import type { FilterOptions } from '../../../domain/repositories/ITransactionRepository';

interface TransactionTableProps {
  transactions: Transaction[];
  isLoading: boolean;
  filterOptions?: FilterOptions;
  selectedMonth: string;
  onMonthChange: (month: string) => void;
  selectedCategory: string;
  onCategoryChange: (cat: string) => void;
  selectedStatus: string;
  onStatusChange: (status: string) => void;
  searchQuery: string;
  onSearchChange: (query: string) => void;
  onEdit?: (transaction: Transaction) => void;
}

export const TransactionTable: React.FC<TransactionTableProps> = ({
  transactions,
  isLoading,
  filterOptions,
  selectedMonth,
  onMonthChange,
  selectedCategory,
  onCategoryChange,
  selectedStatus,
  onStatusChange,
  searchQuery,
  onSearchChange,
  onEdit,
}) => {
  const formatCurrency = (val: number) => {
    return new Intl.NumberFormat('pt-BR', {
      style: 'currency',
      currency: 'BRL',
    }).format(val || 0);
  };

  const formatDate = (dateStr: string) => {
    if (!dateStr) return '';
    const parts = dateStr.split('-');
    if (parts.length === 3) return `${parts[2]}/${parts[1]}/${parts[0]}`;
    return dateStr;
  };

  const formatMonth = (month: string) => {
    const [yearStr, monthStr] = month.split('-');
    if (!yearStr || !monthStr) return month;
    const label = new Intl.DateTimeFormat('pt-BR', { month: 'short', year: 'numeric' }).format(
      new Date(Number(yearStr), Number(monthStr) - 1, 1)
    );
    const normalized = label.replace('.', '').replace(' de ', '/');
    return normalized.charAt(0).toUpperCase() + normalized.slice(1);
  };

  const { layout, visible, toggle, move, moveBefore, reset } = useColumnLayout();
  const [draggingColumn, setDraggingColumn] = useState<ColumnKey | null>(null);

  type SortKey = Exclude<ColumnKey, 'actions'>;
  const [sort, setSort] = useState<{ key: SortKey; direction: 'asc' | 'desc' } | null>(null);

  // Filtros por coluna: estado transitório (não persiste, como a ordenação).
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [columnFilters, setColumnFilters] = useState<Record<string, string>>({});
  const [amountMin, setAmountMin] = useState('');
  const [amountMax, setAmountMax] = useState('');

  const normalize = (value: string) =>
    value
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim();

  const filterValueFor = (tx: Transaction, key: ColumnKey): string => {
    switch (key) {
      case 'description':
        return tx.description;
      case 'category':
        return tx.category;
      case 'account':
        return tx.account;
      case 'payment':
        return tx.payment_method;
      case 'type':
        return tx.type;
      case 'status':
        return tx.isPaid() ? 'pago' : 'pendente';
      default:
        return '';
    }
  };

  const activeFilterCount =
    Object.values(columnFilters).filter((value) => value.trim() !== '').length +
    (amountMin !== '' || amountMax !== '' ? 1 : 0);

  const clearColumnFilters = () => {
    setColumnFilters({});
    setAmountMin('');
    setAmountMax('');
  };

  const filteredTransactions = useMemo(() => {
    const entries = Object.entries(columnFilters).filter(([, value]) => value.trim() !== '');
    const min = amountMin.trim() !== '' ? Number(amountMin) : null;
    const max = amountMax.trim() !== '' ? Number(amountMax) : null;
    const hasAmount = min !== null || max !== null;

    if (entries.length === 0 && !hasAmount) return transactions;

    return transactions.filter((tx) => {
      for (const [key, raw] of entries) {
        const wanted = normalize(raw);
        const current = normalize(filterValueFor(tx, key as ColumnKey));
        // Tipo e status são seleção exata; texto é "contém", sem acento.
        const exact = key === 'type' || key === 'status';
        if (exact ? current !== wanted : !current.includes(wanted)) return false;
      }
      if (min !== null && tx.amount < min) return false;
      if (max !== null && tx.amount > max) return false;
      return true;
    });
  }, [transactions, columnFilters, amountMin, amountMax]);

  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const reportRepository = useMemo(() => new ApiReportRepository(), []);

  const exportActiveView = async () => {
    setExporting(true);
    setExportError(null);
    try {
      // Exporta o que está em tela: colunas visíveis (sem "Ações") + filtros.
      const blob = await reportRepository.downloadStatement({
        month: selectedMonth || undefined,
        category: selectedCategory || columnFilters.category || undefined,
        status: selectedStatus || undefined,
        search: searchQuery || undefined,
        description: columnFilters.description || undefined,
        categoryColumn: undefined,
        account: columnFilters.account || undefined,
        payment: columnFilters.payment || undefined,
        type: columnFilters.type || undefined,
        amountMin: amountMin || undefined,
        amountMax: amountMax || undefined,
        columns: visible.filter((key) => key !== 'actions'),
      });

      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `finscope_extrato_${selectedMonth || 'todos'}.xlsx`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : 'Falha ao exportar');
    } finally {
      setExporting(false);
    }
  };

  const toggleSort = (key: SortKey) => {
    setSort((previous) => {
      if (!previous || previous.key !== key) return { key, direction: 'asc' };
      if (previous.direction === 'asc') return { key, direction: 'desc' };
      return null;
    });
  };

  const sortValue = (tx: Transaction, key: SortKey): string | number => {
    switch (key) {
      case 'date':
        return tx.date;
      case 'amount':
        // Sinal: receita entra, despesa sai, transferência não altera o total.
        return tx.isIncome() ? tx.amount : tx.type === 'Transferência' ? 0 : -tx.amount;
      case 'status':
        return tx.isPaid() ? 1 : 0;
      case 'type':
        return tx.type;
      case 'description':
        return tx.description;
      case 'category':
        return tx.category;
      case 'account':
        return tx.account;
      case 'payment':
        return tx.payment_method;
      default:
        return '';
    }
  };

  const sortedTransactions = useMemo(() => {
    if (!sort) return filteredTransactions;
    const factor = sort.direction === 'asc' ? 1 : -1;
    return [...filteredTransactions].sort((a, b) => {
      const left = sortValue(a, sort.key);
      const right = sortValue(b, sort.key);
      if (typeof left === 'number' && typeof right === 'number') {
        return (left - right) * factor;
      }
      return String(left).localeCompare(String(right), 'pt-BR', {
        sensitivity: 'base',
      }) * factor;
    });
  }, [filteredTransactions, sort]);

  // Rolagem horizontal espelhada: a barra nativa fica na base da tabela, longe
  // demais em tabelas grandes. O espelho fica preso na base da viewport.
  const tableContainerRef = useRef<HTMLDivElement>(null);
  const scrollMirrorRef = useRef<HTMLDivElement>(null);
  const [scrollWidth, setScrollWidth] = useState(0);
  const [viewportWidth, setViewportWidth] = useState(0);
  const [mirrorBox, setMirrorBox] = useState<{ left: number; width: number } | null>(null);
  const [tableVisible, setTableVisible] = useState(false);

  useEffect(() => {
    const node = tableContainerRef.current;
    if (!node) return;

    const update = () => {
      const rect = node.getBoundingClientRect();
      setScrollWidth(node.scrollWidth);
      setViewportWidth(node.clientWidth);
      setMirrorBox({ left: rect.left, width: rect.width });
    };

    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
    return () => {
      observer.disconnect();
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', update);
    };
  }, [visible.length]);

  // A barra espelhada só aparece enquanto a tabela está em tela.
  useEffect(() => {
    const node = tableContainerRef.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      ([entry]) => setTableVisible(entry.isIntersecting),
      { threshold: 0 }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const syncScroll = (source: 'table' | 'mirror') => {
    const table = tableContainerRef.current;
    const mirror = scrollMirrorRef.current;
    if (!table || !mirror) return;
    if (source === 'table' && Math.abs(mirror.scrollLeft - table.scrollLeft) > 1) {
      mirror.scrollLeft = table.scrollLeft;
    }
    if (source === 'mirror' && Math.abs(table.scrollLeft - mirror.scrollLeft) > 1) {
      table.scrollLeft = mirror.scrollLeft;
    }
  };

  const canScroll = scrollWidth > viewportWidth + 1;

  // Pan por arraste no corpo (desktop). Limiar de 6px para não confundir com
  // clique de edição; o clique seguinte a um pan é suprimido.
  const panRef = useRef<{ pointerId: number | null; startX: number; startLeft: number; moved: boolean }>({
    pointerId: null,
    startX: 0,
    startLeft: 0,
    moved: false,
  });
  const suppressClickRef = useRef(false);

  const handlePanStart = (event: React.PointerEvent<HTMLTableElement>) => {
    if (event.pointerType !== 'mouse' || event.button !== 0) return;
    const target = event.target as HTMLElement;
    if (target.closest('button, a, input, select, textarea')) return;

    const container = tableContainerRef.current;
    if (!container || container.scrollWidth <= container.clientWidth) return;

    panRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startLeft: container.scrollLeft,
      moved: false,
    };
    suppressClickRef.current = false;
  };

  const handlePanMove = (event: React.PointerEvent<HTMLTableElement>) => {
    const pan = panRef.current;
    const container = tableContainerRef.current;
    if (!container || pan.pointerId === null || pan.pointerId !== event.pointerId) return;

    const delta = event.clientX - pan.startX;
    if (!pan.moved) {
      if (Math.abs(delta) < 6) return;
      pan.moved = true;
      try {
        event.currentTarget.setPointerCapture(event.pointerId);
      } catch {
        // Ponteiro sintético/fora da árvore: segue sem captura.
      }
      container.classList.add('is-panning');
      document.body.style.userSelect = 'none';
    }

    container.scrollLeft = pan.startLeft - delta;
  };

  const handlePanEnd = () => {
    const pan = panRef.current;
    if (pan.pointerId === null) return;

    if (pan.moved) {
      suppressClickRef.current = true;
      tableContainerRef.current?.classList.remove('is-panning');
      document.body.style.userSelect = '';
    }
    panRef.current = { pointerId: null, startX: 0, startLeft: 0, moved: false };
  };

  // O mês atual nem sempre tem lançamentos (logo, não vem em filterOptions),
  // mas precisa aparecer como opção para o extrato abrir no mês corrente.
  const monthOptions = useMemo(() => {
    const months = new Set(filterOptions?.months ?? []);
    months.add(currentPeriod());
    return Array.from(months)
      .filter(Boolean)
      .sort((a, b) => b.localeCompare(a));
  }, [filterOptions?.months]);

  return (
    <section className="transactions-section glass-panel card-hover">
      <div className="section-header-wrap">
        <h2>Extrato de Lançamentos</h2>
        <div className="filters-bar">
          <div className="search-box">
            <Search size={16} />
            <input
              type="text"
              placeholder="Buscar lançamento..."
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
            />
          </div>

          <div className="filters-row">
            <select
              className="custom-select"
              value={selectedMonth}
              onChange={(e) => onMonthChange(e.target.value)}
            >
              <option value="">Todos Meses</option>
              {monthOptions.map((m) => (
                <option key={m} value={m}>{formatMonth(m)}</option>
              ))}
            </select>

            <select
              className="custom-select"
              value={selectedCategory}
              onChange={(e) => onCategoryChange(e.target.value)}
            >
              <option value="">Categorias</option>
              {filterOptions?.categories.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>

            <select
              className="custom-select"
              value={selectedStatus}
              onChange={(e) => onStatusChange(e.target.value)}
            >
              <option value="">Status</option>
              <option value="sim">Pagos</option>
              <option value="não">Pendentes</option>
            </select>

            <button
              type="button"
              className={`columns-menu-trigger${filtersOpen ? ' filters-trigger--open' : ''}`}
              aria-expanded={filtersOpen}
              onClick={() => setFiltersOpen((value) => !value)}
            >
              <Filter size={16} aria-hidden="true" />
              <span>Filtros</span>
              {activeFilterCount > 0 && <span className="columns-menu-badge">{activeFilterCount}</span>}
            </button>

            {activeFilterCount > 0 && (
              <button type="button" className="filters-clear" onClick={clearColumnFilters}>
                <X size={14} aria-hidden="true" />
                <span>Limpar</span>
              </button>
            )}

            <ColumnsMenu layout={layout} onToggle={toggle} onMove={move} onReset={reset} />

            <button
              type="button"
              className="export-btn"
              onClick={exportActiveView}
              disabled={exporting}
              title="Exportar o extrato como está na tela (.xlsx)"
            >
              <Download size={16} aria-hidden="true" />
              <span>{exporting ? 'Exportando…' : 'Exportar'}</span>
            </button>
          </div>
        </div>
      </div>

      {exportError && (
        <p className="export-error" role="alert">
          Não foi possível exportar: {exportError}
        </p>
      )}

      <div
        className="table-container"
        ref={tableContainerRef}
        onScroll={() => syncScroll('table')}
        tabIndex={0}
        role="region"
        aria-label="Tabela de lançamentos"
      >
        <table
          className="data-table"
          onPointerDown={handlePanStart}
          onPointerMove={handlePanMove}
          onPointerUp={handlePanEnd}
          onPointerCancel={handlePanEnd}
          onPointerLeave={handlePanEnd}
        >
          <thead>
            <tr>
              {visible.map((key) => {
                const column = COLUMN_DEFS.find((item) => item.key === key);
                const required = isRequired(key);
                const sortable = key !== 'actions';
                const active = sort?.key === key ? sort.direction : null;
                return (
                  <th
                    key={key}
                    scope="col"
                    aria-sort={
                      active === 'asc' ? 'ascending' : active === 'desc' ? 'descending' : 'none'
                    }
                    draggable={!required}
                    title={required ? undefined : 'Arraste para reordenar'}
                    onDragStart={() => setDraggingColumn(key)}
                    onDragEnter={() => {
                      if (draggingColumn && draggingColumn !== key) {
                        moveBefore(draggingColumn, key);
                      }
                    }}
                    onDragOver={(event) => event.preventDefault()}
                    onDragEnd={() => setDraggingColumn(null)}
                    className={`column-header${draggingColumn === key ? ' column-header--dragging' : ''}`}
                  >
                    {!required && <span className="column-grip" aria-hidden="true" />}
                    {sortable ? (
                      <button
                        type="button"
                        className={`column-sort${active ? ' column-sort--active' : ''}`}
                        onClick={() => toggleSort(key as SortKey)}
                      >
                        {column?.label ?? key}
                        {active === 'asc' ? (
                          <ArrowUp size={12} aria-hidden="true" />
                        ) : active === 'desc' ? (
                          <ArrowDown size={12} aria-hidden="true" />
                        ) : (
                          <ArrowUpDown size={12} aria-hidden="true" className="column-sort-idle" />
                        )}
                      </button>
                    ) : (
                      (column?.label ?? key)
                    )}
                  </th>
                );
              })}
            </tr>
            {filtersOpen && (
              <tr className="filter-row">
                {visible.map((key) => (
                  <th key={key} scope="col">
                    {key === 'type' ? (
                      <select
                        className="column-filter"
                        aria-label="Filtrar por tipo"
                        value={columnFilters.type ?? ''}
                        onChange={(event) =>
                          setColumnFilters((previous) => ({ ...previous, type: event.target.value }))
                        }
                      >
                        <option value="">Todos</option>
                        <option value="Despesa">Despesa</option>
                        <option value="Receita">Receita</option>
                        <option value="Transferência">Transferência</option>
                      </select>
                    ) : key === 'status' ? (
                      <select
                        className="column-filter"
                        aria-label="Filtrar por status"
                        value={columnFilters.status ?? ''}
                        onChange={(event) =>
                          setColumnFilters((previous) => ({ ...previous, status: event.target.value }))
                        }
                      >
                        <option value="">Todos</option>
                        <option value="pago">Pago</option>
                        <option value="pendente">Pendente</option>
                      </select>
                    ) : key === 'amount' ? (
                      <span className="column-filter-amount">
                        <input
                          type="number"
                          className="column-filter"
                          placeholder="mín"
                          aria-label="Valor mínimo"
                          value={amountMin}
                          onChange={(event) => setAmountMin(event.target.value)}
                        />
                        <input
                          type="number"
                          className="column-filter"
                          placeholder="máx"
                          aria-label="Valor máximo"
                          value={amountMax}
                          onChange={(event) => setAmountMax(event.target.value)}
                        />
                      </span>
                    ) : key === 'date' || key === 'actions' ? null : (
                      <input
                        type="text"
                        className="column-filter"
                        placeholder="filtrar"
                        aria-label={`Filtrar por ${COLUMN_DEFS.find((c) => c.key === key)?.label ?? key}`}
                        value={columnFilters[key] ?? ''}
                        onChange={(event) =>
                          setColumnFilters((previous) => ({ ...previous, [key]: event.target.value }))
                        }
                      />
                    )}
                  </th>
                ))}
              </tr>
            )}
          </thead>
          <tbody>
            {isLoading ? (
              <tr>
                <td colSpan={visible.length} className="loading-cell">
                  Carregando lançamentos...
                </td>
              </tr>
            ) : transactions.length === 0 ? (
              <tr>
                <td colSpan={visible.length} className="loading-cell">
                  Nenhum lançamento encontrado.
                </td>
              </tr>
            ) : (
              sortedTransactions.map((tx) => {
                const isIncome = tx.isIncome();
                const isTransfer = tx.type === 'Transferência';
                const amountClass = isIncome
                  ? 'amount-income'
                  : isTransfer
                    ? 'amount-transfer'
                    : 'amount-expense';
                const prefix = isIncome ? '+' : isTransfer ? '' : '-';

                const renderCell = (key: ColumnKey): React.ReactNode => {
                  switch (key) {
                    case 'date':
                      return formatDate(tx.date);
                    case 'type':
                      return (
                        <Badge variant={isIncome ? 'income' : isTransfer ? 'transfer' : 'expense'}>
                          {tx.type}
                        </Badge>
                      );
                    case 'description':
                      return <strong>{tx.description}</strong>;
                    case 'category':
                      return tx.category;
                    case 'account':
                      return tx.account;
                    case 'payment':
                      return tx.payment_method;
                    case 'amount':
                      return (
                        <span className={amountClass}>
                          {prefix}
                          {formatCurrency(tx.amount)}
                        </span>
                      );
                    case 'status':
                      return (
                        <Badge variant={tx.isPaid() ? 'paid' : 'pending'}>
                          {tx.isPaid() ? 'Pago' : 'Pendente'}
                        </Badge>
                      );
                    case 'actions':
                      return onEdit ? (
                        <button
                          type="button"
                          className="row-action"
                          title="Editar lançamento"
                          aria-label={`Editar ${tx.description}`}
                          onClick={(event) => {
                            event.stopPropagation();
                            onEdit(tx);
                          }}
                        >
                          <Pencil size={15} />
                        </button>
                      ) : null;
                    default:
                      return null;
                  }
                };

                return (
                  <tr
                    key={tx.id}
                    className={onEdit ? 'transaction-row' : undefined}
                    onClick={
                      onEdit
                        ? () => {
                            if (suppressClickRef.current) {
                              suppressClickRef.current = false;
                              return;
                            }
                            onEdit(tx);
                          }
                        : undefined
                    }
                  >
                    {visible.map((key) => (
                      <td key={key}>{renderCell(key)}</td>
                    ))}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Portal: o card tem backdrop-filter, que aprisiona position: fixed. */}
      {canScroll &&
        tableVisible &&
        mirrorBox &&
        createPortal(
          <div
            className="table-scroll-mirror"
            style={{ left: `${mirrorBox.left}px`, width: `${mirrorBox.width}px` }}
            ref={scrollMirrorRef}
            onScroll={() => syncScroll('mirror')}
            aria-hidden="true"
          >
            <div className="table-scroll-mirror-inner" style={{ width: `${scrollWidth}px` }} />
          </div>,
          document.body
        )}
    </section>
  );
};
