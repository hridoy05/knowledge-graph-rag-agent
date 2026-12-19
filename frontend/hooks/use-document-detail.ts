"use client";

import { useEffect, useRef, useState } from "react";

import {
  createDocumentDetailController,
  type DocumentDetailController,
  type DocumentDetailControllerOptions,
  type DocumentDetailState,
} from "@/lib/document-detail-controller";

export interface UseDocumentDetailResult extends DocumentDetailState {
  refresh: DocumentDetailController["refresh"];
  loadMorePages: DocumentDetailController["loadMorePages"];
  reloadPages: DocumentDetailController["reloadPages"];
  loadMoreChunks: DocumentDetailController["loadMoreChunks"];
  reloadChunks: DocumentDetailController["reloadChunks"];
  deleteDocument: DocumentDetailController["deleteDocument"];
}

export function useDocumentDetail(
  options: DocumentDetailControllerOptions,
): UseDocumentDetailResult {
  const controllerRef = useRef<DocumentDetailController | null>(null);
  if (controllerRef.current === null) {
    controllerRef.current = createDocumentDetailController(options);
  }
  const controller = controllerRef.current;
  const [state, setState] = useState<DocumentDetailState>(() =>
    controller.getState(),
  );

  useEffect(() => {
    const unsubscribe = controller.subscribe(() => {
      setState(controller.getState());
    });
    setState(controller.getState());
    void controller.start();
    return () => {
      unsubscribe();
      controller.dispose();
    };
  }, [controller]);

  return {
    ...state,
    refresh: controller.refresh,
    loadMorePages: controller.loadMorePages,
    reloadPages: controller.reloadPages,
    loadMoreChunks: controller.loadMoreChunks,
    reloadChunks: controller.reloadChunks,
    deleteDocument: controller.deleteDocument,
  };
}
