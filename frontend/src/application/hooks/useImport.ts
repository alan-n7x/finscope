import { useMutation, useQueryClient } from '@tanstack/react-query';

export interface ImportTransaction {
  id: string;
  date: string;
  type: string;
  description: string;
  amount: number;
  status: 'NEW' | 'MATCHED' | 'IGNORED';
  category?: string;
  account?: string;
  similarity_score?: number;
  matched_transaction_id?: string;
}

export interface BalanceSnapshot {
  date: string;
  balance: number;
}

export interface ImportPreviewResponse {
  transactions: ImportTransaction[];
  account_guess?: string;
  snapshots?: BalanceSnapshot[];
}

/** Extrai a mensagem do backend (FastAPI usa `detail`) com fallback amigável. */
const readErrorMessage = async (res: Response, fallback: string): Promise<string> => {
  try {
    const data = await res.json();
    const detail = data?.detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => (typeof item?.msg === 'string' ? item.msg : null))
        .filter((msg): msg is string => Boolean(msg));
      if (messages.length) {
        return messages.join('; ');
      }
    }
  } catch {
    // Resposta sem JSON: mantém a mensagem padrão.
  }
  return fallback;
};

export const useUploadExtrato = () => {
  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);

      const res = await fetch('/api/transactions/import/upload', {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        throw new Error(
          await readErrorMessage(res, 'Não foi possível processar o arquivo.'),
        );
      }

      const data: ImportPreviewResponse = await res.json();
      return data;
    },
  });
};

export const useConfirmImport = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { transactions: ImportTransaction[]; snapshots?: BalanceSnapshot[] }) => {
      const res = await fetch('/api/transactions/import/confirm', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        throw new Error(
          await readErrorMessage(res, 'Não foi possível confirmar a importação.'),
        );
      }

      return res.json();
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['analytics'] });
    },
  });
};
