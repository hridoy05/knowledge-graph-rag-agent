import {
  DocumentsApiError,
  deleteDocument as apiDeleteDocument,
  fetchDocument,
  fetchDocumentChunks,
  fetchDocumentPages,
  type DocumentChunk,
  type DocumentDetail,
  type DocumentPage,
} from "@/lib/api/documents";

const ACTIVE_STATES = new Set(["queued", "processing"]);
const PAGE_LIMIT = 25;

export interface DocumentDetailErrorInfo {
  code: string;
  message: string;
  status: number;
}

export interface DocumentDetailState {
  document: DocumentDetail | null;
  loading: boolean;
  loadError: DocumentDetailErrorInfo | null;
  pages: DocumentPage[];
  pagesNextCursor: string | null;
  pagesLoading: boolean;
  pagesError: DocumentDetailErrorInfo | null;
  chunks: DocumentChunk[];
  chunksNextCursor: string | null;
  chunksLoading: boolean;
  chunksError: DocumentDetailErrorInfo | null;
  deleting: boolean;
  deleteError: DocumentDetailErrorInfo | null;
}

export interface DocumentDetailControllerOptions {
  documentId: string;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  pollIntervalMs?: number;
}

function toErrorInfo(error: unknown): DocumentDetailErrorInfo {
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

export class DocumentDetailController {
  private state: DocumentDetailState = {
    document: null,
    loading: true,
    loadError: null,
    pages: [],
    pagesNextCursor: null,
    pagesLoading: false,
    pagesError: null,
    chunks: [],
    chunksNextCursor: null,
    chunksLoading: false,
    chunksError: null,
    deleting: false,
    deleteError: null,
  };
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setInterval> | null = null;
  private started = false;
  private disposed = false;
  private readonly documentId: string;
  private readonly baseUrl?: string;
  private readonly fetchImpl?: typeof fetch;
  private readonly pollIntervalMs: number;

  constructor(options: DocumentDetailControllerOptions) {
    this.documentId = options.documentId;
    this.baseUrl = options.baseUrl;
    this.fetchImpl = options.fetchImpl;
    this.pollIntervalMs = options.pollIntervalMs ?? 2000;
  }

  getState = (): DocumentDetailState => this.state;

  private apiOptions(): { baseUrl?: string; fetchImpl?: typeof fetch } {
    return { baseUrl: this.baseUrl, fetchImpl: this.fetchImpl };
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  private setState(patch: Partial<DocumentDetailState>): void {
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

  private isActive(): boolean {
    const document = this.state.document;
    return document !== null && ACTIVE_STATES.has(document.ingestion.state);
  }

  private syncPolling(): void {
    const active = this.isActive();
    if (active && this.timer === null && !this.disposed) {
      this.timer = setInterval(() => {
        void this.refresh();
      }, this.pollIntervalMs);
    } else if (!active) {
      this.clearTimer();
    }
  }

  start = async (): Promise<void> => {
    if (this.started) {
      return;
    }
    this.started = true;
    this.disposed = false;
    await this.refresh();
  };

  refresh = async (): Promise<void> => {
    const wasActive = this.isActive();
    const hadDocument = this.state.document !== null;
    try {
      const document = await fetchDocument(this.documentId, this.apiOptions());
      if (this.disposed) {
        return;
      }
      this.setState({
        document,
        loading: false,
        loadError: null,
      });
      this.syncPolling();
      if (
        !hadDocument ||
        (wasActive && !ACTIVE_STATES.has(document.ingestion.state))
      ) {
        await Promise.all([this.loadPages(true), this.loadChunks(true)]);
      }
    } catch (error) {
      if (this.disposed) {
        return;
      }
      this.setState({
        loading: false,
        loadError: toErrorInfo(error),
      });
      this.syncPolling();
    }
  };

  private async loadPages(reset: boolean): Promise<void> {
    const cursor = reset ? null : this.state.pagesNextCursor;
    if (!reset && cursor === null) {
      return;
    }
    this.setState({
      pagesLoading: true,
      pagesError: null,
      ...(reset ? { pages: [], pagesNextCursor: null } : {}),
    });
    try {
      const list = await fetchDocumentPages(
        this.documentId,
        { limit: PAGE_LIMIT, cursor },
        this.apiOptions(),
      );
      if (this.disposed) {
        return;
      }
      this.setState({
        pages: reset ? list.items : [...this.state.pages, ...list.items],
        pagesNextCursor: list.next_cursor,
        pagesLoading: false,
        pagesError: null,
      });
    } catch (error) {
      if (this.disposed) {
        return;
      }
      this.setState({
        pagesLoading: false,
        pagesError: toErrorInfo(error),
      });
    }
  }

  private async loadChunks(reset: boolean): Promise<void> {
    const cursor = reset ? null : this.state.chunksNextCursor;
    if (!reset && cursor === null) {
      return;
    }
    this.setState({
      chunksLoading: true,
      chunksError: null,
      ...(reset ? { chunks: [], chunksNextCursor: null } : {}),
    });
    try {
      const list = await fetchDocumentChunks(
        this.documentId,
        { limit: PAGE_LIMIT, cursor },
        this.apiOptions(),
      );
      if (this.disposed) {
        return;
      }
      this.setState({
        chunks: reset ? list.items : [...this.state.chunks, ...list.items],
        chunksNextCursor: list.next_cursor,
        chunksLoading: false,
        chunksError: null,
      });
    } catch (error) {
      if (this.disposed) {
        return;
      }
      this.setState({
        chunksLoading: false,
        chunksError: toErrorInfo(error),
      });
    }
  }

  loadMorePages = async (): Promise<void> => {
    await this.loadPages(false);
  };

  reloadPages = async (): Promise<void> => {
    await this.loadPages(true);
  };

  loadMoreChunks = async (): Promise<void> => {
    await this.loadChunks(false);
  };

  reloadChunks = async (): Promise<void> => {
    await this.loadChunks(true);
  };

  deleteDocument = async (): Promise<boolean> => {
    this.setState({ deleting: true, deleteError: null });
    try {
      await apiDeleteDocument(this.documentId, this.apiOptions());
      if (!this.disposed) {
        this.setState({ deleting: false });
      }
      return true;
    } catch (error) {
      if (!this.disposed) {
        this.setState({
          deleting: false,
          deleteError: toErrorInfo(error),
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

export function createDocumentDetailController(
  options: DocumentDetailControllerOptions,
): DocumentDetailController {
  return new DocumentDetailController(options);
}
