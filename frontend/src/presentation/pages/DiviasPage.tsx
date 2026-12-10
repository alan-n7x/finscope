import React, { useEffect, useState } from 'react';
import { useDashboard, useDeleteDebt } from '../../application/hooks/useDashboard';
import type { Debt } from '../../domain/entities/Debt';
import { DebtsSidebar } from '../features/debts/DebtsSidebar';
import { Button } from '../components/ui/Button';
import { Modal } from '../components/ui/Modal';

export const DiviasPage: React.FC = () => {
  const [selectedMonth] = useState('2026-08');
  const { data: dashboardData } = useDashboard(selectedMonth);
  const [debtToDelete, setDebtToDelete] = useState<Debt | null>(null);
  const [feedback, setFeedback] = useState('');
  const deleteDebt = useDeleteDebt();

  useEffect(() => {
    if (!feedback) return undefined;
    const timeout = window.setTimeout(() => setFeedback(''), 4000);
    return () => window.clearTimeout(timeout);
  }, [feedback]);

  const confirmDelete = () => {
    if (!debtToDelete) return;
    deleteDebt.mutate(debtToDelete.id, {
      onSuccess: () => {
        setDebtToDelete(null);
        setFeedback('Dívida excluída.');
      },
    });
  };

  return (
    <div className="page-content">
      <div className="page-header">
        <div className="page-title-group">
          <h1 className="page-title">Dívidas & Compromissos</h1>
          <p className="page-subtitle">Parcelas e vencimentos em aberto</p>
        </div>
      </div>

      <DebtsSidebar
        debts={dashboardData?.debts || []}
        fullPage
        onDeleteDebt={(debt) => {
          deleteDebt.reset();
          setDebtToDelete(debt);
        }}
      />

      <Modal
        isOpen={Boolean(debtToDelete)}
        onClose={() => {
          if (!deleteDebt.isPending) setDebtToDelete(null);
        }}
        title="Excluir dívida?"
      >
        <div className="modal-body">
          <p>
            A dívida de <strong>{debtToDelete?.creditor}</strong> será removida do Finscope.
          </p>
          <p className="subtitle">
            Lançamentos anteriores permanecem no extrato e deixam de ficar vinculados a esta dívida.
          </p>
          {deleteDebt.isError && (
            <p className="debt-delete-error" role="alert">{deleteDebt.error.message}</p>
          )}
        </div>
        <div className="modal-footer">
          <Button
            type="button"
            variant="secondary"
            onClick={() => setDebtToDelete(null)}
            disabled={deleteDebt.isPending}
          >
            Cancelar
          </Button>
          <Button
            type="button"
            variant="danger"
            onClick={confirmDelete}
            disabled={deleteDebt.isPending}
          >
            {deleteDebt.isPending ? 'Excluindo…' : 'Excluir dívida'}
          </Button>
        </div>
      </Modal>

      {feedback && <div className="toast" role="status">{feedback}</div>}
    </div>
  );
};
