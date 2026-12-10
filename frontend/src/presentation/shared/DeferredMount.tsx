import React, { Suspense, useEffect, useRef, useState } from 'react';

interface DeferredMountProps {
  children: React.ReactNode;
  /** Distância antes de entrar na tela em que o carregamento começa. */
  rootMargin?: string;
}

/**
 * Adia o carregamento de um bloco até ele se aproximar da viewport.
 *
 * O estado só muda depois do primeiro paint (efeito passivo), então o chunk
 * pesado nunca disputa banda com o conteúdo da dobra inicial. Em navegador sem
 * `IntersectionObserver`, carrega imediatamente.
 */
export const DeferredMount: React.FC<DeferredMountProps> = ({
  children,
  rootMargin = '200px',
}) => {
  const slotRef = useRef<HTMLDivElement>(null);
  const [shouldMount, setShouldMount] = useState(false);

  useEffect(() => {
    const node = slotRef.current;
    if (!node || shouldMount) return;

    if (typeof IntersectionObserver === 'undefined') {
      setShouldMount(true);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setShouldMount(true);
          observer.disconnect();
        }
      },
      { rootMargin }
    );

    observer.observe(node);
    return () => observer.disconnect();
  }, [rootMargin, shouldMount]);

  return (
    <div ref={slotRef} className="deferred-slot">
      {shouldMount ? (
        <Suspense fallback={<div className="skeleton chart-skeleton" aria-hidden="true" />}>
          {children}
        </Suspense>
      ) : (
        <div className="skeleton chart-skeleton" aria-hidden="true" />
      )}
    </div>
  );
};
