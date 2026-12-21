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

export function formatCount(value: number): string {
  return countFormatter.format(value);
}

export function shortId(value: string): string {
  return value.slice(0, 8);
}
