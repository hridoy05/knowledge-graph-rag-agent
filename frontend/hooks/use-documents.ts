"use client";

import { useEffect, useRef, useState } from "react";

import {
  createDocumentsController,
  type DocumentsControllerOptions,
  type DocumentsState,
  type DocumentsController,
} from "@/lib/documents-controller";

export interface UseDocumentsResult extends DocumentsState {
  refresh: DocumentsController["refresh"];
  upload: DocumentsController["upload"];
  retry: DocumentsController["retry"];
  setSearch: DocumentsController["setSearch"];
  setSort: DocumentsController["setSort"];
  setStateFilter: DocumentsController["setStateFilter"];
}

export function useDocuments(
  options: DocumentsControllerOptions = {},
): UseDocumentsResult {
  const controllerRef = useRef<DocumentsController | null>(null);
  if (controllerRef.current === null) {
    controllerRef.current = createDocumentsController(options);
  }
  const controller = controllerRef.current;
  const [state, setState] = useState<DocumentsState>(() => controller.getState());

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
    upload: controller.upload,
    retry: controller.retry,
    setSearch: controller.setSearch,
    setSort: controller.setSort,
    setStateFilter: controller.setStateFilter,
  };
}
