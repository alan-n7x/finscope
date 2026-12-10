import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  defaultLayout,
  isRequired,
  loadLayout,
  moveBefore as moveBeforeIn,
  moveBy as moveByIn,
  saveLayout,
  visibleColumns,
  type ColumnKey,
  type ColumnLayout,
} from './columnLayout';

/** Estado das colunas do Extrato, persistido no dispositivo. */
export function useColumnLayout() {
  const [layout, setLayout] = useState<ColumnLayout>(() => loadLayout());

  useEffect(() => {
    saveLayout(layout);
  }, [layout]);

  const toggle = useCallback((key: ColumnKey) => {
    if (isRequired(key)) return;
    setLayout((previous) => ({
      ...previous,
      hidden: previous.hidden.includes(key)
        ? previous.hidden.filter((item) => item !== key)
        : [...previous.hidden, key],
    }));
  }, []);

  const move = useCallback((key: ColumnKey, delta: number) => {
    setLayout((previous) => ({ ...previous, order: moveByIn(previous.order, key, delta) }));
  }, []);

  const moveBefore = useCallback((source: ColumnKey, target: ColumnKey) => {
    setLayout((previous) => ({ ...previous, order: moveBeforeIn(previous.order, source, target) }));
  }, []);

  const reset = useCallback(() => setLayout(defaultLayout()), []);

  const visible = useMemo(() => visibleColumns(layout), [layout]);

  return { layout, visible, toggle, move, moveBefore, reset };
}
