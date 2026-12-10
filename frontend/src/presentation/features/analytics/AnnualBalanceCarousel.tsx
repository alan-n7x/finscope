import React from 'react';
import { useYearlyBalance } from '../../../application/hooks/useYearlyBalance';
import type { YearlyBalanceDayPoint } from '../../../domain/value-objects/YearlyBalance';

interface AnnualBalanceCarouselProps {
  year: string;
}

const MONTH_LABELS = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];
const MONTH_NAMES = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
];

const POSITIVE = '#10b981';
const NEGATIVE = '#ef4444';

const formatCurrency = (val: number) =>
  new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val ?? 0);

const formatFull = (val: number) =>
  new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(val ?? 0);

/** Corpo do sparkline: SVG próprio (12 minigráficos do recharts pesariam demais). */
const Sparkline: React.FC<{ points: YearlyBalanceDayPoint[]; id: string }> = ({ points, id }) => {
  const W = 100;
  const H = 44;
  const PAD = 4;

  if (points.length === 0) {
    return <div className="annual-spark-empty" aria-hidden="true" />;
  }

  const values = points.map((point) => point.balance);
  const max = Math.max(...values, 0);
  const min = Math.min(...values, 0);
  const span = max - min || 1;
  // Série sem variação: desenha uma linha reta na base em vez de esticar o
  // pequeno ruído até a borda (o que daria a falsa impressão de movimento).
  const flat = Math.max(...values) === Math.min(...values);

  const x = (index: number) => (points.length === 1 ? W / 2 : (index / (points.length - 1)) * W);
  const yReal = (value: number) => H - PAD - ((value - min) / span) * (H - PAD * 2);
  const yDisplay = (value: number) => (flat ? H - PAD : yReal(value));

  const line = points
    .map((point, index) => `${index === 0 ? 'M' : 'L'}${x(index).toFixed(2)},${yDisplay(point.balance).toFixed(2)}`)
    .join(' ');
  const area = `${line} L${W},${H} L0,${H} Z`;

  const last = points[points.length - 1];
  const lastNegative = last.balance < 0;
  // O zero precisa da escala real, mesmo quando a linha é desenhada reta.
  const zeroFraction = values.every((value) => value >= 0)
    ? 1
    : values.every((value) => value < 0)
      ? 0
      : yReal(0) / H;

  return (
    <svg
      className="annual-spark"
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={`sparkStroke-${id}`} x1="0" y1="0" x2="0" y2={H} gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={POSITIVE} />
          <stop offset={`${(zeroFraction * 100).toFixed(2)}%`} stopColor={POSITIVE} />
          <stop offset={`${(zeroFraction * 100).toFixed(2)}%`} stopColor={NEGATIVE} />
          <stop offset="100%" stopColor={NEGATIVE} />
        </linearGradient>
        <linearGradient id={`sparkFill-${id}`} x1="0" y1="0" x2="0" y2={H} gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={POSITIVE} stopOpacity={0.28} />
          <stop offset={`${(zeroFraction * 100).toFixed(2)}%`} stopColor={POSITIVE} stopOpacity={0.06} />
          <stop offset={`${(zeroFraction * 100).toFixed(2)}%`} stopColor={NEGATIVE} stopOpacity={0.06} />
          <stop offset="100%" stopColor={NEGATIVE} stopOpacity={0.28} />
        </linearGradient>
      </defs>

      <path d={area} fill={`url(#sparkFill-${id})`} />
      <path
        d={line}
        fill="none"
        stroke={`url(#sparkStroke-${id})`}
        strokeWidth={2}
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
      />
      <circle
        cx={x(points.length - 1)}
        cy={yDisplay(last.balance)}
        r={2.6}
        fill={lastNegative ? NEGATIVE : POSITIVE}
        stroke="var(--bg-dark)"
        strokeWidth={1}
      />
    </svg>
  );
};

export const AnnualBalanceCarousel: React.FC<AnnualBalanceCarouselProps> = ({ year }) => {
  const { data, isLoading, isError } = useYearlyBalance(year);
  const items = data?.items ?? [];
  const hasProjection = items.some((item) => item.is_projected);
  const hasNegative = items.some((item) =>
    item.points.some((point) => point.balance < 0)
  );

  if (isLoading && items.length === 0) {
    return (
      <div className="chart-card glass-panel" aria-busy="true" aria-label="Carregando saldo anual">
        <div className="skeleton skeleton-text" />
        <div className="annual-carousel">
          {[0, 1, 2, 3, 4].map((idx) => (
            <div key={idx} className="skeleton annual-month-skeleton" aria-hidden="true" />
          ))}
        </div>
      </div>
    );
  }

  if (isError) {
    return (
      <div className="chart-card glass-panel">
        <h3>Saldo mês a mês</h3>
        <p className="loading-cell">Não foi possível carregar a série anual.</p>
      </div>
    );
  }

  return (
    <div className="chart-card glass-panel card-hover">
      <div className="chart-header">
        <h3>Saldo mês a mês</h3>
        <span className="chart-subtitle">
          Fechamento de cada mês{hasProjection ? ' · tracejado = projetado' : ''}
        </span>
      </div>

      <ul className="annual-carousel" aria-label={`Saldo de fechamento por mês em ${year}`}>
        {items.map((item) => {
          const [, monthStr] = item.month.split('-');
          const monthIndex = Number(monthStr) - 1;
          const label = MONTH_LABELS[monthIndex] ?? monthStr;
          const fullName = MONTH_NAMES[monthIndex] ?? monthStr;
          const negative = item.balance < 0;

          return (
            <li
              key={item.month}
              className={`annual-month-card${item.is_projected ? ' annual-month-card--projected' : ''}`}
              aria-label={`${fullName}: ${formatFull(item.balance)}${item.is_projected ? ', projetado' : ''}`}
            >
              <span className="annual-month-label">{label}</span>
              <Sparkline points={item.points} id={item.month.replace('-', '')} />
              <span
                className="annual-month-value"
                style={{ color: negative ? NEGATIVE : undefined }}
              >
                {formatCurrency(item.balance)}
              </span>
            </li>
          );
        })}
      </ul>

      {hasNegative && (
        <p className="annual-note">
          Meses em vermelho fecharam com saldo negativo.
        </p>
      )}
      {hasProjection && (
        <p className="annual-note annual-note--projected">
          <span className="annual-legend-dash" aria-hidden="true" /> Meses tracejados são projeção com base nos
          lançamentos pendentes.
        </p>
      )}
    </div>
  );
};
