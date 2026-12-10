import React from 'react';
import { Link2, SlidersHorizontal, Tags } from 'lucide-react';

const sections = [
  {
    icon: SlidersHorizontal,
    title: 'Preferências',
    description: 'Ajustes de exibição e comportamento do Finscope.',
  },
  {
    icon: Tags,
    title: 'Contas e categorias',
    description: 'Organização das contas e categorias usadas nos lançamentos.',
  },
  {
    icon: Link2,
    title: 'Conexões',
    description: 'Serviços conectados e opções de importação de dados.',
  },
];

export const SettingsPage: React.FC = () => (
  <div className="page-content">
    <div className="page-header">
      <div className="page-title-group">
        <h1 className="page-title">Configurações</h1>
        <p className="page-subtitle">Um espaço para ajustar como você usa o Finscope.</p>
      </div>
    </div>

    <section className="settings-intro" aria-labelledby="settings-intro-title">
      <span className="settings-eyebrow">Em planejamento</span>
      <h2 id="settings-intro-title">O que faz sentido configurar por aqui?</h2>
      <p>
        Esta área pode reunir preferências pessoais, organização financeira e conexões.
        Os tópicos abaixo são um ponto de partida para definir o que entra primeiro.
      </p>
    </section>

    <div className="settings-grid">
      {sections.map(({ icon: Icon, title, description }) => (
        <article className="settings-card glass-panel" key={title}>
          <span className="settings-card-icon"><Icon size={19} aria-hidden="true" /></span>
          <div>
            <h3>{title}</h3>
            <p>{description}</p>
          </div>
          <span className="settings-card-status">A definir</span>
        </article>
      ))}
    </div>
  </div>
);
