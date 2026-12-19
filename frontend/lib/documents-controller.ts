import {
  DocumentsApiError,
  fetchDocument,
  fetchDocuments,
  fetchUploadConfig,
  retryIngestion,
  uploadDocument,
  type DocumentSort,
  type DocumentStateFilter,
  type DocumentSummary,
  type FetchDocumentsParams,
  type IngestionStatus,
  type UploadConfig,
} from "@/lib/api/documents";
import { validateUploadSelection } from "@/lib/documents-validation";

const ACTIVE_STATES = new Set(["queued", "processing"]);

export interface DocumentListItem extends DocumentSummary {
  ingestion?: IngestionStatus;
}

export interface DocumentsErrorInfo {
  code: string;
  message: string;
  status: number;
}

export interface DocumentsState {
  documents: DocumentListItem[];
  nextCursor: string | null;
  search: string;
  sort: DocumentSort;
  stateFilter: DocumentStateFilter;
  uploadConfig: UploadConfig | null;
  loading: boolean;
  loadError: DocumentsErrorInfo | null;
  uploading: boolean;
  uploadError: DocumentsErrorInfo | null;
  retryingId: string | null;
  retryError: DocumentsErrorInfo | null;
}

export interface DocumentsControllerOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  pollIntervalMs?: number;
}

export function hasActiveIngestion(
  documents: ReadonlyArray<Pick<DocumentSummary, "ingestion_state">>,
): boolean {
  return documents.some((document) =>
    ACTIVE_STATES.has(document.ingestion_state),
  );
}

export function canRetryIngestion(state: string): boolean {
  return state === "failed" || state === "partially_completed";
}

function toErrorInfo(error: unknown): DocumentsErrorInfo {
  if (error instanceof DocumentsApiError) {
    return {
      code: error.code,
      message: error.message,
      status: error.status,
    };
  }
  return {
    code: "unexpected_error",
    message: "An unexpected error occurred.",
    status: 0,
  };
}

export class DocumentsController {
  private state: DocumentsState = {
    documents: [],
    nextCursor: null,
    search: "",
    sort: "uploaded_desc",
    stateFilter: "all",
    uploadConfig: null,
    loading: true,
    loadError: null,
    uploading: false,
    uploadError: null,
    retryingId: null,
    retryError: null,
  };
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setInterval> | null = null;
  private started = false;
  private disposed = false;
  private refreshVersion = 0;
  private readonly baseUrl?: string;
  private readonly fetchImpl?: typeof fetch;
  private readonly pollIntervalMs: number;

  constructor(options: DocumentsControllerOptions = {}) {
    this.baseUrl = options.baseUrl;
    this.fetchImpl = options.fetchImpl;
    this.pollIntervalMs = options.pollIntervalMs ?? 2000;
  }

  getState = (): DocumentsState => this.state;

  private apiOptions(): { baseUrl?: string; fetchImpl?: typeof fetch } {
    return { baseUrl: this.baseUrl, fetchImpl: this.fetchImpl };
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  private setState(patch: Partial<DocumentsState>): void {
    this.state = { ...this.state, ...patch };
    for (const listener of this.listeners) {
      listener();
    }
  }

  private clearTimer(): void {
    if (this.timer !== null) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  private syncPolling(): void {
    const active = hasActiveIngestion(this.state.documents);
    if (active && this.timer === null && !this.disposed) {
      this.timer = setInterval(() => {
        void this.refresh();
      }, this.pollIntervalMs);
    } else if (!active) {
      this.clearTimer();
    }
  }

  private async enrichDocuments(
    items: DocumentSummary[],
  ): Promise<DocumentListItem[]> {
    return Promise.all(
      items.map(async (item) => {
        if (item.ingestion_state === "completed") {
          return item;
        }
        try {
          const detail = await fetchDocument(item.id, this.apiOptions());
          return { ...item, ingestion: detail.ingestion };
        } catch {
          return item;
        }
      }),
    );
  }

  private async loadUploadConfig(): Promise<void> {
    try {
      const config = await fetchUploadConfig(this.apiOptions());
      if (this.disposed) {
        return;
      }
      this.setState({ uploadConfig: config });
    } catch {
      if (this.disposed) {
        return;
      }
      this.setState({ uploadConfig: null });
    }
  }

  start = async (): Promise<void> => {
    if (this.started) {
      return;
    }
    this.started = true;
    this.disposed = false;
    await this.loadUploadConfig();
    if (this.disposed) {
      return;
    }
    await this.refresh();
  };

  private queryParams(): FetchDocumentsParams {
    const params: FetchDocumentsParams = {};
    const search = this.state.search.trim();
    if (search) {
      params.q = search;
    }
    if (this.state.stateFilter !== "all") {
      params.state = this.state.stateFilter;
    }
    if (this.state.sort !== "uploaded_desc") {
      params.sort = this.state.sort;
    }
    return params;
  }

  refresh = async (): Promise<void> => {
    const version = ++this.refreshVersion;
    try {
      if (this.state.uploadConfig === null) {
        await this.loadUploadConfig();
        if (this.disposed || version !== this.refreshVersion) {
          return;
        }
      }
      const list = await fetchDocuments(this.queryParams(), this.apiOptions());
      if (this.disposed || version !== this.refreshVersion) {
        return;
      }
      const documents = await this.enrichDocuments(list.items);
      if (this.disposed || version !== this.refreshVersion) {
        return;
      }
      this.setState({
        documents,
        nextCursor: list.next_cursor,
        loading: false,
        loadError: null,
      });
      this.syncPolling();
    } catch (error) {
      if (this.disposed || version !== this.refreshVersion) {
        return;
      }
      this.setState({
        loading: false,
        loadError: toErrorInfo(error),
      });
      this.syncPolling();
    }
  };

  setSearch = async (search: string): Promise<void> => {
    this.setState({ search, nextCursor: null });
    await this.refresh();
  };

  setSort = async (sort: DocumentSort): Promise<void> => {
    this.setState({ sort, nextCursor: null });
    await this.refresh();
  };

  setStateFilter = async (stateFilter: DocumentStateFilter): Promise<void> => {
    this.setState({ stateFilter, nextCursor: null });
    await this.refresh();
  };

  upload = async (file: File): Promise<boolean> => {
    const validationError = validateUploadSelection(file, this.state.uploadConfig);
    if (validationError !== null) {
      this.setState({
        uploading: false,
        uploadError: {
          code: "invalid_file",
          message: validationError,
          status: 0,
        },
      });
      return false;
    }
    this.setState({ uploading: true, uploadError: null });
    try {
      await uploadDocument(file, this.apiOptions());
      await this.refresh();
      if (!this.disposed) {
        this.setState({ uploading: false });
      }
      return true;
    } catch (error) {
      if (!this.disposed) {
        this.setState({
          uploading: false,
          uploadError: toErrorInfo(error),
        });
      }
      return false;
    }
  };

  retry = async (documentId: string): Promise<boolean> => {
    this.setState({ retryingId: documentId, retryError: null });
    try {
      await retryIngestion(documentId, this.apiOptions());
      await this.refresh();
      if (!this.disposed) {
        this.setState({ retryingId: null });
      }
      return true;
    } catch (error) {
      if (!this.disposed) {
        this.setState({
          retryingId: null,
          retryError: toErrorInfo(error),
        });
      }
      return false;
    }
  };

  dispose = (): void => {
    this.disposed = true;
    this.started = false;
    this.clearTimer();
  };
}

export function createDocumentsController(
  options: DocumentsControllerOptions = {},
): DocumentsController {
  return new DocumentsController(options);
}
