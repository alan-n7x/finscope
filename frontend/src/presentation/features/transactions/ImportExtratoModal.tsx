import React, { useEffect, useRef, useState } from 'react';
import { UploadCloud, CheckCircle, AlertTriangle, XCircle } from 'lucide-react';
import { useUploadExtrato, useConfirmImport } from '../../../application/hooks/useImport';
import type { ImportTransaction, BalanceSnapshot } from '../../../application/hooks/useImport';
import { useFilterOptions } from '../../../application/hooks/useTransactions';
import { Modal } from '../../components/ui/Modal';
import { Button } from '../../components/ui/Button';

const FALLBACK_CATEGORIES = [
  'Alimentação',
  'Assinaturas',
  'Carro',
  'Dívidas',
  'Estorno / Reembolso',
  'Outros',
  'Salário',
  'Telefone',
  'Transferência interna',
  'Transporte',
];

interface ImportExtratoModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImported?: (message: string) => void;
}

export const ImportExtratoModal: React.FC<ImportExtratoModalProps> = ({ isOpen, onClose, onImported }) => {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<ImportTransaction[]>([]);
  const [accountGuess, setAccountGuess] = useState<string>('');
  const [snapshots, setSnapshots] = useState<BalanceSnapshot[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const uploadExtrato = useUploadExtrato();
  const confirmImport = useConfirmImport();
  const { data: options } = useFilterOptions();
  const categories = options?.categories?.length ? options.categories : FALLBACK_CATEGORIES;

  useEffect(() => {
    if (!isOpen) {
      setPreview([]);
      setSnapshots([]);
      setIsDragging(false);
      setError(null);
    }
  }, [isOpen]);

  const handleFile = async (file: File) => {
    setError(null);
    try {
      const res = await uploadExtrato.mutateAsync(file);
      setPreview(res.transactions);
      setAccountGuess(res.account_guess || 'Itaú - Conta corrente');
      setSnapshots(res.snapshots || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao processar arquivo.');
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    // Permite selecionar o mesmo arquivo novamente depois de um erro.
    e.target.value = '';
    if (file) {
      await handleFile(file);
    }
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (!isDragging) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const nextTarget = e.relatedTarget as Node | null;
    if (nextTarget && e.currentTarget.contains(nextTarget)) {
      return;
    }
    setIsDragging(false);
  };

  const handleDrop = async (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await handleFile(file);
    }
  };

  const handleToggleStatus = (id: string) => {
    setPreview(prev => prev.map(t => {
      if (t.id === id) {
        const nextStatus = t.status === 'NEW' ? 'IGNORED' : t.status === 'IGNORED' ? 'MATCHED' : 'NEW';
        return { ...t, status: nextStatus };
      }
      return t;
    }));
  };

  const handleCategoryChange = (id: string, category: string) => {
    setPreview(prev => prev.map(t => (
      t.id === id ? { ...t, category } : t
    )));
  };

  const handleConfirm = async () => {
    setError(null);
    // Assign guessed account to NEW items
    const toImport = preview.map(t => ({
      ...t,
      account: accountGuess
    }));

    try {
      const result = await confirmImport.mutateAsync({ transactions: toImport, snapshots });
      setPreview([]);
      setSnapshots([]);
      onClose();
      onImported?.(result?.message || 'Importação concluída!');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao confirmar importação.');
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Importar Extrato Bancário">
      <div className="import-modal-content">
        {error && (
          <div className="import-error" role="alert">
            <AlertTriangle size={18} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {!preview.length && (
          <div
            className={`upload-zone ${isDragging ? 'upload-zone--dragging' : ''}`}
            onClick={() => fileInputRef.current?.click()}
            onDragEnter={handleDragOver}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            role="button"
            tabIndex={0}
            aria-label="Selecionar ou arrastar extrato OFX ou PDF"
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
          >
            <input
              type="file"
              ref={fileInputRef}
              style={{ display: 'none' }}
              accept=".ofx,.pdf"
              onChange={handleFileChange}
            />
            {uploadExtrato.isPending ? (
              <p>Analisando extrato...</p>
            ) : (
              <>
                <UploadCloud size={48} className="upload-icon" />
                <h3>Arraste o OFX ou PDF ou clique aqui</h3>
                <p>Suporta OFX e PDFs do Itaú ou Mercado Pago.</p>
              </>
            )}
          </div>
        )}

        {preview.length > 0 && (
          <div className="preview-zone">
            <div className="preview-header">
              <h4>Revisão de Lançamentos</h4>
              <p>Conta identificada: <strong>{accountGuess}</strong></p>
            </div>
            <p className="preview-hint">
              Ajuste a categoria dos itens novos antes de confirmar.
            </p>

            <div className="preview-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ação</th>
                    <th>Data</th>
                    <th>Descrição</th>
                    <th>Categoria</th>
                    <th>Valor</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.map(t => {
                    const rowCategories = t.category && !categories.includes(t.category)
                      ? [t.category, ...categories]
                      : categories;
                    return (
                    <tr key={t.id} className={`status-row status-${t.status.toLowerCase()}`}>
                      <td>
                        <button
                          type="button"
                          className={`btn-status-toggle ${t.status.toLowerCase()}`}
                          onClick={() => handleToggleStatus(t.id)}
                        >
                          {t.status === 'NEW' && <CheckCircle size={18} />}
                          {t.status === 'MATCHED' && <AlertTriangle size={18} />}
                          {t.status === 'IGNORED' && <XCircle size={18} />}
                        </button>
                      </td>
                      <td>{t.date}</td>
                      <td>{t.description}</td>
                      <td>
                        <select
                          className="custom-select import-category-select"
                          value={t.category || 'Outros'}
                          onChange={(e) => handleCategoryChange(t.id, e.target.value)}
                          disabled={t.status !== 'NEW'}
                          aria-label={`Categoria de ${t.description}`}
                        >
                          {rowCategories.map(category => (
                            <option key={category} value={category}>{category}</option>
                          ))}
                        </select>
                      </td>
                      <td style={{ color: t.type === 'Receita' ? '#10b981' : '#ef4444' }}>
                        {t.type === 'Receita' ? '+' : '-'} R$ {t.amount.toFixed(2)}
                      </td>
                      <td>
                        {t.status === 'NEW' && <span className="badge badge-new">Adicionar Novo</span>}
                        {t.status === 'MATCHED' && <span className="badge badge-matched">Já Conciliado</span>}
                        {t.status === 'IGNORED' && <span className="badge badge-ignored">Ignorar</span>}
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="preview-actions">
              <Button variant="secondary" onClick={() => setPreview([])}>Cancelar</Button>
              <Button
                variant="primary"
                onClick={handleConfirm}
                disabled={confirmImport.isPending}
              >
                {confirmImport.isPending ? 'Salvando...' : 'Confirmar Importação'}
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
};
