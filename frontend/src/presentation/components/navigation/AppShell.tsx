import React, { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  LayoutDashboard,
  List,
  BarChart2,
  CreditCard,
  Plus,
  Database,
  Menu,
  ChevronLeft,
  Wallet,
  Upload,
} from 'lucide-react';
import { NewTransactionModal } from '../../features/transactions/NewTransactionModal';
import { ImportExtratoModal } from '../../features/transactions/ImportExtratoModal';
import { useCreateTransaction } from '../../../application/hooks/useTransactions';
import { useFilterOptions } from '../../../application/hooks/useTransactions';
import type { CreateTransactionDTO } from '../../../domain/repositories/ITransactionRepository';

const navItems = [
  { to: '/',         icon: LayoutDashboard, label: 'Dashboard' },
  { to: '/extrato',  icon: List,            label: 'Extrato'   },
  { to: '/analytics',icon: BarChart2,       label: 'Analytics' },
  { to: '/dividas',  icon: CreditCard,      label: 'Dívidas'   },
];

export const AppShell: React.FC = () => {
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isImportModalOpen, setIsImportModalOpen] = useState(false);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const { data: filterOptions } = useFilterOptions();
  const createTx = useCreateTransaction();

  const handleCreate = async (dto: CreateTransactionDTO) => {
    await createTx.mutateAsync(dto);
    setToast('Lançamento salvo!');
    setTimeout(() => setToast(null), 4000);
  };

  const showToast = (message: string) => {
    setToast(message);
    setTimeout(() => setToast(null), 4000);
  };

  const toggleSidebar = () => {
    setIsSidebarCollapsed(!isSidebarCollapsed);
  };

  return (
    <div className="shell">
      {/* ── Desktop/Tablet Sidebar ── */}
      <aside
        id="primary-sidebar"
        className={`nav-sidebar ${!isSidebarCollapsed ? 'nav-sidebar--expanded' : ''}`}
      >
        <div className="nav-brand">
          <div className="logo-icon">
            <Wallet size={20} />
          </div>
          <span className="nav-brand-label">Finscope</span>
          <button
            type="button"
            className="toggle-sidebar"
            onClick={toggleSidebar}
            aria-label={isSidebarCollapsed ? 'Abrir menu lateral' : 'Fechar menu lateral'}
            aria-expanded={!isSidebarCollapsed}
            aria-controls="primary-sidebar"
            data-tooltip={isSidebarCollapsed ? 'Abrir menu' : undefined}
          >
            {isSidebarCollapsed ? <Menu size={18} /> : <ChevronLeft size={18} />}
          </button>
        </div>

          <nav className="nav-items" aria-label="Navegação principal">
            {navItems.map(({ to, icon: Icon, label }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                aria-label={label}
                data-tooltip={label}
                className={({ isActive }) =>
                  `nav-item ${isActive ? 'nav-item--active' : ''}`
                }
              >
                <Icon size={20} aria-hidden="true" />
                <span className="nav-item-label">{label}</span>
              </NavLink>
            ))}
            <button
              type="button"
              className="nav-item nav-item--action"
              onClick={() => setIsImportModalOpen(true)}
              aria-label="Importar extrato"
              data-tooltip="Importar"
            >
              <Upload size={20} aria-hidden="true" />
              <span className="nav-item-label">Importar</span>
            </button>
          </nav>

          <div className="nav-footer">
            <button
              type="button"
              className="nav-fab-sidebar"
              onClick={() => setIsModalOpen(true)}
              aria-label="Novo Lançamento"
              data-tooltip="Novo Lançamento"
            >
              <Plus size={18} aria-hidden="true" />
              <span className="nav-item-label">Novo Lançamento</span>
            </button>
            <div
              className="nav-status"
              aria-label="PostgreSQL conectado"
              data-tooltip="PostgreSQL"
            >
              <Database size={14} aria-hidden="true" />
              <span className="nav-item-label">PostgreSQL</span>
            </div>
          </div>
        </aside>

        {/* ── Main Content ── */}
        <main className="shell-main">
          <Outlet />
        </main>

      {/* ── Mobile Bottom Navigation Bar ── */}
      <nav className="bottom-nav">
        {navItems.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `bottom-nav-item ${isActive ? 'bottom-nav-item--active' : ''}`
            }
          >
            <Icon size={22} />
            <span>{label}</span>
          </NavLink>
        ))}

        {/* Import action */}
        <button
          type="button"
          className="bottom-nav-item bottom-nav-item--button"
          onClick={() => setIsImportModalOpen(true)}
          aria-label="Importar extrato"
        >
          <Upload size={22} aria-hidden="true" />
          <span>Importar</span>
        </button>

        {/* FAB button in the center */}
        <button
          className="bottom-nav-fab"
          onClick={() => setIsModalOpen(true)}
          aria-label="Novo Lançamento"
        >
          <Plus size={24} />
        </button>
      </nav>

      {/* ── Modal ── */}
      <NewTransactionModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        filterOptions={filterOptions}
        onSubmit={handleCreate}
      />

      <ImportExtratoModal
        isOpen={isImportModalOpen}
        onClose={() => setIsImportModalOpen(false)}
        onImported={showToast}
      />

      {/* ── Toast ── */}
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
};
