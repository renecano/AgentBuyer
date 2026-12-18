import { useLayoutEffect, useRef } from "react";

/**
 * Ref que siempre apunta al último valor recibido (patrón "latest ref").
 *
 * Para listeners, timers y arranques de un solo disparo que se registran una vez pero
 * deben llamar al handler VIGENTE (con el estado del último render), no al de su
 * registro. El ref se actualiza en un layout effect, nunca durante el render: escribir
 * un ref mientras React renderiza rompe la pureza del render (8.2, react-hooks/refs).
 */
export function useLatest<T>(value: T) {
  const ref = useRef(value);
  useLayoutEffect(() => {
    ref.current = value;
  });
  return ref;
}
