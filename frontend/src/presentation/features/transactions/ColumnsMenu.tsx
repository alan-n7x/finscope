import React, { useEffect, useRef, useState } from 'react';
import { ArrowDown, ArrowUp, Columns3, RotateCcw } from 'lucide-react';
import { COLUMN_DEFS, isRequired, type ColumnKey, type ColumnLayout } from './columnLayout';

interface ColumnsMenuProps {
  layout: ColumnLayout;
  onToggle: (key: ColumnKey) => void;
  onMove: (key: ColumnKey, delta: number) => void;
  onReset: () => void;
}

/**
 * Menu de colunas do Extrato.
 *
 * A ordem também pode ser ajustada pelas setas: arraste no cabeçalho é ótimo no
 * desktop, mas HTML5 drag não funciona em touch e não é operável por teclado.
 * As setas cobrem os dois casos.
 */
export const ColumnsMenu: React.FC<ColumnsMenuProps> = ({ layout, onToggle, onMove, onReset }) => {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    const onPointerDown = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };

    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const hiddenCount = layout.hidden.length;

  return (
    <div className="columns-menu" ref={containerRef}>
      <button
        type="button"
        className="columns-menu-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <Columns3 size={16} aria-hidden="true" />
        <span>Colunas</span>
        {hiddenCount > 0 && <span className="columns-menu-badge">{layout.order.length - hiddenCount}</span>}
      </button>

      {open && (
        <div className="columns-panel" role="dialog" aria-label="Configurar colunas do extrato">
          <div className="columns-panel-header">
            <strong>Colunas</strong>
            <button type="button" className="columns-reset" onClick={onReset}>
              <RotateCcw size={13} aria-hidden="true" />
              Restaurar
            </button>
          </div>

          <ul className="columns-list">
            {layout.order.map((key, index) => {
              const column = COLUMN_DEFS.find((item) => item.key === key);
              if (!column) return null;
              const required = isRequired(key);
              const visible = !layout.hidden.includes(key);

              return (
                <li key={key} className="columns-item">
                  <label className="columns-item-label">
                    <input
                      type="checkbox"
                      checked={visible}
                      disabled={required}
                      onChange={() => onToggle(key)}
                    />
                    <span>{column.label}</span>
                    {required && <span className="columns-item-lock">fixa</span>}
                  </label>

                  <div className="columns-item-actions">
                    <button
                      type="button"
                      className="columns-move"
                      onClick={() => onMove(key, -1)}
                      disabled={index === 0}
                      aria-label={`Mover ${column.label} para cima`}
                    >
                      <ArrowUp size={13} />
                    </button>
                    <button
                      type="button"
                      className="columns-move"
                      onClick={() => onMove(key, 1)}
                      disabled={index === layout.order.length - 1}
                      aria-label={`Mover ${column.label} para baixo`}
                    >
                      <ArrowDown size={13} />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>

          <p className="columns-panel-hint">
            Arraste o cabeçalho da tabela para reordenar.
          </p>
        </div>
      )}
    </div>
  );
};
