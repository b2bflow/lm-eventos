import { useRef } from "react";

/** Margem em volta da página na área de edição; em cima fica a barra de visualização. */
export const STAGE_PAD = 48;
export const STAGE_PAD_TOP = 72;

export const COLOR_SWATCHES = ["#FFFFFF", "#D3986B", "#CD853F", "#000000", "#1F1F1F", "#7A2E1F", "#F5E6D3", "#9CA3AF"];

/** Edição que vira um passo só no desfazer: o primeiro ajuste depois de focar guarda o estado anterior. */
export function useLiveEdit(checkpoint: () => void) {
  const armed = useRef(false);
  return {
    begin: () => {
      armed.current = true;
    },
    touch: () => {
      if (armed.current) {
        armed.current = false;
        checkpoint();
      }
    },
  };
}
