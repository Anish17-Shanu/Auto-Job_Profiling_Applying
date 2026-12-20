const PATHS = {
  home: "M3 10.5 12 3l9 7.5M5 9.5V21h14V9.5",
  jobs: "M4 7h16v13H4zM9 7V4h6v3M4 12h16",
  matches: "M12 3l2.4 5.1 5.6.7-4.1 3.9 1.1 5.5L12 15.6 6.9 18.2l1.1-5.5L4 8.8l5.6-.7z",
  applications: "M4 4h16v16H4zM8 9h8M8 13h8M8 17h5",
  candidates: "M16 20v-1.5a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4V20M9.5 4.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7zM17 8h4M19 6v4",
  sources: "M9 3v4M15 3v4M5 7h14v5a7 7 0 0 1-14 0zM12 19v3",
  users: "M17 20v-1.5a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4V20M10 4.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7zM21 20v-1.5a4 4 0 0 0-3-3.87M17 4.6a3.5 3.5 0 0 1 0 6.8",
  settings: "M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06-2.12 2.12-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V20.3h-3v-.09a1.7 1.7 0 0 0-1.03-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06-2.12-2.12.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.56-1.03H3v-3h.04A1.7 1.7 0 0 0 4.6 9.94a1.7 1.7 0 0 0-.34-1.87l-.06-.06L6.32 5.9l.06.06a1.7 1.7 0 0 0 1.87.34A1.7 1.7 0 0 0 9.28 4.7V4.6h3v.1a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06 2.12 2.12-.06.06a1.7 1.7 0 0 0-.34 1.87 1.7 1.7 0 0 0 1.56 1.03H20v3h-.04A1.7 1.7 0 0 0 19.4 15z",
  audit: "M12 3l8 3v6c0 4.5-3.2 7.9-8 9-4.8-1.1-8-4.5-8-9V6zM9 12l2 2 4-4",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  logout: "M9 21H4V3h5M16 17l5-5-5-5M21 12H9",
  plus: "M12 5v14M5 12h14",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.35-4.35",
  download: "M12 3v12M7 11l5 5 5-5M4 21h16",
  external: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  refresh: "M20 11a8 8 0 0 0-14.9-4M4 5v6h6M4 13a8 8 0 0 0 14.9 4M20 19v-6h-6",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6",
  check: "M4 12.5 9 17.5 20 6.5",
  close: "M6 6l12 12M18 6L6 18",
  chevron: "M9 6l6 6-6 6",
  menu: "M4 7h16M4 12h16M4 17h16",
  upload: "M12 21V9M7 13l5-5 5 5M4 3h16",
  clipboard: "M9 4h6v3H9zM7 5H5v16h14V5h-2M8 11h8M8 15h6",
  link: "M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1",
  warning: "M12 3 2 21h20zM12 9v5M12 18h.01",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2"
};

export function Icon({ name, size = 20, className = "" }) {
  const path = PATHS[name];
  if (!path) return null;
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d={path} />
    </svg>
  );
}
