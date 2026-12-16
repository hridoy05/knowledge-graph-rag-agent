import type { UploadConfig } from "@/lib/api/documents";

export interface FileSelection {
  name: string;
  size: number;
  type?: string;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KiB`;
  }
  if (bytes < 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
  }
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GiB`;
}

export function fileExtension(filename: string): string {
  const index = filename.lastIndexOf(".");
  return index >= 0 ? filename.slice(index).toLowerCase() : "";
}

export function validateUploadSelection(
  file: FileSelection,
  config: UploadConfig | null,
): string | null {
  if (config === null) {
    return "Upload limits are not available yet. Try again once the backend is reachable.";
  }
  const allowedExtensions = config.allowed_extensions.map((value) =>
    value.toLowerCase(),
  );
  const extension = fileExtension(file.name);
  if (!allowedExtensions.includes(extension)) {
    return `Unsupported file type. Allowed extensions: ${allowedExtensions.join(", ")}.`;
  }
  if (file.size > config.max_bytes) {
    return `File exceeds the maximum upload size of ${config.max_bytes} bytes (${formatBytes(
      config.max_bytes,
    )}).`;
  }
  if (
    file.type &&
    config.allowed_content_types.length > 0 &&
    !config.allowed_content_types
      .map((value) => value.toLowerCase())
      .includes(file.type.toLowerCase())
  ) {
    return `Unsupported content type. Allowed types: ${config.allowed_content_types.join(", ")}.`;
  }
  return null;
}
