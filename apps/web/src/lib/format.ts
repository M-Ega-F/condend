const TIME_ZONE = "Asia/Jakarta";

const dateTimeFormatter = new Intl.DateTimeFormat("id-ID", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TIME_ZONE,
});

const longDateFormatter = new Intl.DateTimeFormat("id-ID", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: TIME_ZONE,
});

const shortDateFormatter = new Intl.DateTimeFormat("id-ID", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: TIME_ZONE,
});

const countFormatter = new Intl.NumberFormat("id-ID");

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return "belum ada";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "waktu tidak valid";
  }
  return `${dateTimeFormatter.format(date)} WIB`;
}

export function formatLongDate(date: Date = new Date()): string {
  return longDateFormatter.format(date);
}

export function formatShortDate(date: Date = new Date()): string {
  return shortDateFormatter.format(date);
}

const fileSizeFormatter = new Intl.NumberFormat("id-ID", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

export function formatCount(value: number): string {
  return countFormatter.format(value);
}

const unitFormatter = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 1 });

export function formatUnits(value: number): string {
  return unitFormatter.format(value);
}

export function shortId(value: string): string {
  return value.slice(0, 8);
}

export function formatDuration(seconds: number | string | null | undefined): string {
  if (seconds === null || seconds === undefined) {
    return "belum ada";
  }
  const value = Number(seconds);
  if (!Number.isFinite(value) || value <= 0) {
    return "belum ada";
  }
  const total = Math.round(value);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}

export function formatFileSize(bytes: number | string | null | undefined): string {
  if (bytes === null || bytes === undefined) {
    return "belum ada";
  }
  const value = Number(bytes);
  if (!Number.isFinite(value) || value <= 0) {
    return "belum ada";
  }
  const mb = value / (1024 * 1024);
  return `${fileSizeFormatter.format(mb)} MB`;
}
