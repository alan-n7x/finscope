import React from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  ReferenceLine,
} from 'recharts';
import { useYearlyBalance } from '../../../application/hooks/useYearlyBalance';
import type { YearlyBalancePoint } from '../../../domain/value-objects/YearlyBalance';

interface AnnualBalanceChartProps {
  year: string;
}

const MONTH_LABELS = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];

const POSITIVE = '#10b981';
const NEGATIVE = '#ef4444';
const PROJECTED = '#f59e0b';

const formatCurrency = (val: number, maximumFractionDigits = 0) =>
  new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    maximumFractionDigits,
  }).format(val ?? 0);

const formatCompact = (val: number) =>
  new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(val ?? 0);

interface ChartPoint {
  mes: string;
  mesCompleto: string;
  Realizado: number | null;
  Projetado: number | null;
  valor: number;
  projetado: boolean;
}

const buildSeries = (items: YearlyBalancePoint[]): ChartPoint[] => {
  const lastRealized = items.reduce(
    (last, item, index) => (item.is_projected ? last : index),
    -1
  );

  return items.map((item, index) => {
    const [yearStr, monthStr] = item.month.split('-');
    const monthIndex = Number(monthStr) - 1;
    const monthName = MONTH_LABELS[monthIndex] ?? monthStr;

    return {
      mes: monthName,
      mesCompleto: `${monthName}/${yearStr}`,
      // O último mês realizado também abre a série projetada: sem esse ponto
      // repetido, as duas linhas ficariam desconectadas no gráfico.
      Realizado: item.is_projected ? null : item.balance,
      Projetado: item.is_projected || index === lastRealized ? item.balance : null,
      valor: item.balance,
      projetado: item.is_projected,
    };
  });
};

export const AnnualBalanceChart: React.FC<AnnualBalanceChartProps> = ({ year }) => {
  const { data, isLoading, isError } = useYearlyBalance(year);

  const items = data?.items ?? [];
  const series = buildSeries(items);
  const values = items.map((item) => item.balance);

  // Domínio do eixo Y sempre inclui o zero: é o que permite mostrar saldo
  // negativo descendo abaixo da linha de base, em vez de escondê-lo.
  const max = Math.max(0, ...values);
  const min = Math.min(0, ...values);
  const span = max - min;
  // Fração (a partir do topo) onde o zero fica. O gradiente troca de verde
  // para vermelho exatamente ali.
  const zeroFraction = span === 0 ? 1 : max / span;
  const hasNegative = min < 0;
  // Ano todo zerado: sem um domínio mínimo o eixo fica degenerado (0 a 0).
  const yMax = span === 0 ? (min + 1) : max;
  const hasProjection = items.some((item) => item.is_projected);
  // Valores pequenos (centavos) ficariam todos "R$ 0" no formato compacto.
  const axisTickFormatter = (val: number) =>
    Math.max(Math.abs(max), Math.abs(min)) < 10 ? formatCurrency(val, 2) : formatCompact(val);

  const lastPoint = items.length > 0 ? items[items.length - 1] : null;
  const realizedCount = items.filter((item) => !item.is_projected).length;

  const ariaSummary = items.length === 0
    ? 'Sem dados de saldo para o ano.'
    : `Saldo de ${formatCurrency(values[0])} em janeiro a ${formatCurrency(
        lastPoint?.balance ?? 0
      )} em dezembro. ${realizedCount} meses realizados e ${
        12 - realizedCount
      } projetados.${hasNegative ? ' Há meses com saldo negativo.' : ''}`;

  const CustomTooltip = ({ active, payload }: any) => {
    if (!active || !payload || payload.length === 0) return null;
    const point: ChartPoint = payload[0].payload;
    return (
      <div className="chart-tooltip">
        <p className="tooltip-title">{point.mesCompleto}</p>
        <p style={{ color: point.valor < 0 ? NEGATIVE : POSITIVE, margin: '2px 0' }}>
          {formatCurrency(point.valor, 2)}
        </p>
        <p className="tooltip-badge" style={{ color: point.projetado ? PROJECTED : 'var(--text-muted)' }}>
          {point.projetado ? 'Projetado' : 'Realizado'}
        </p>
      </div>
    );
  };

  const NegativeAwareDot = (props: any) => {
    const { cx, cy, payload } = props;
    if (cx == null || cy == null) return <g />;
    return (
      <circle
        cx={cx}
        cy={cy}
        r={3}
        fill={payload.valor < 0 ? NEGATIVE : POSITIVE}
        stroke="var(--bg-dark)"
        strokeWidth={1}
      />
    );
  };

  if (isLoading && items.length === 0) {
    return (
      <div className="chart-card glass-panel" aria-busy="true" aria-label="Carregando saldo anual">
        <div className="skeleton skeleton-text" />
        <div className="skeleton chart-skeleton" aria-hidden="true" />
      </div>
    );
  }

  if (isError) {
    return (
      <div className="chart-card glass-panel">
        <h3>Saldo ao longo do ano</h3>
        <p className="loading-cell">Não foi possível carregar a série anual.</p>
      </div>
    );
  }

  return (
    <div className="chart-card glass-panel card-hover">
      <div className="chart-header">
        <h3>Saldo ao longo do ano</h3>
        <span className="chart-subtitle">
          {hasProjection ? 'Realizado + projeção' : 'Fechamento de cada mês'}
        </span>
      </div>

      <div style={{ width: '100%', height: 260 }} role="img" aria-label={ariaSummary}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={series} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="annualRealizedFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={POSITIVE} stopOpacity={0.35} />
                <stop offset={zeroFraction} stopColor={POSITIVE} stopOpacity={0.05} />
                <stop offset={zeroFraction} stopColor={NEGATIVE} stopOpacity={0.05} />
                <stop offset="100%" stopColor={NEGATIVE} stopOpacity={0.35} />
              </linearGradient>
              <linearGradient id="annualStroke" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={POSITIVE} />
                <stop offset={zeroFraction} stopColor={POSITIVE} />
                <stop offset={zeroFraction} stopColor={NEGATIVE} />
                <stop offset="100%" stopColor={NEGATIVE} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="mes" stroke="#94a3b8" fontSize={12} />
            <YAxis
              stroke="#94a3b8"
              fontSize={12}
              domain={[min, yMax]}
              tickFormatter={axisTickFormatter}
            />
            <Tooltip content={<CustomTooltip />} />
            <Legend wrapperStyle={{ paddingTop: '10px', fontSize: '0.8rem' }} />
            {hasNegative && <ReferenceLine y={0} stroke="rgba(148,163,184,0.45)" strokeDasharray="4 4" />}
            <Area
              type="monotone"
              dataKey="Realizado"
              stroke="url(#annualStroke)"
              fill="url(#annualRealizedFill)"
              strokeWidth={2.5}
              connectNulls={false}
              dot={<NegativeAwareDot />}
              activeDot={{ r: 5 }}
            />
            {hasProjection && (
              <Area
                type="monotone"
                dataKey="Projetado"
                stroke={PROJECTED}
                fill="none"
                strokeWidth={2}
                strokeDasharray="5 4"
                connectNulls={false}
              />
            )}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};
