// Shared by the main window and the apps: names and line icons (24x24, stroked).
window.NASKO_APPS = {
  player: ['Music', 'M9 18a3 3 0 1 1-2-2.800V5l12-2v12.500M9 18V9l10-2M19 15.500a3 3 0 1 1-2-2.800'],
  arcade: ['Play', 'M7 7h10a5 5 0 0 1 4.500 7l-1 2.500a2.500 2.500 0 0 1-4.500 0L15 15H9l-1 1.500a2.500 2.500 0 0 1-4.500 0l-1-2.500A5 5 0 0 1 7 7zM8 10v3M6.500 11.500h3M16 11h0M18 13h0'],
  room: ['Room', 'M4 11l8-7 8 7v9H4zM9 20v-6h6v6'],
  studio: ['Video', 'M3 6h12v12H3zM15 10l6-3v10l-6-3M7 9l4 3-4 3z'],
  calendar: ['Calendar', 'M4 6h16v14H4zM4 10h16M8 3v5M16 3v5'],
  todo: ['To-Do', 'M4 7l2 2 4-4M4 17l2 2 4-4M13 7h7M13 17h7'],
  notes: ['Notes', 'M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h7'],
  automations: ['Automations', 'M12 4a8 8 0 1 0 8 8M12 8v4l3 2M17 3v5h5'],
  files: ['Files', 'M3 6h6l2 2h10v11H3z'],
  mail: ['Mail', 'M3 6h18v12H3zM3 7l9 7 9-7'],
  clipboard: ['Clipboard', 'M8 5H6v16h12V5h-2M9 3h6v4H9zM9 12h6M9 16h4'],
  system: ['System', 'M3 4h18v12H3zM8 20h8M12 16v4M7 12l3-4 3 3 4-4'],
  launcher: ['Launcher', 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z'],
  calculator: ['Calculator', 'M5 3h14v18H5zM8 7h8M8 12h1M12 12h1M16 12h0M8 16h1M12 16h1M16 16h0'],
  weather: ['Weather', 'M7 18h10a4 4 0 0 0 .5-8 6 6 0 0 0-11.4 1.5A3.3 3.3 0 0 0 7 18z'],
  contacts: ['Contacts', 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6'],
  school: ['School', 'M12 4L2 9l10 5 10-5zM6 11.5V17c3 2.6 9 2.6 12 0v-5.500M21.500 9.500V15'],
  chess: ['Chess', 'M9 20h8M8 20c0-5 2-6 2-9L7 12l-1-2 5-5V3c4 1 6 4 6 9 0 4-1 6-1 8'],
  recorder: ['Recorder', 'M12 4a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V7a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4'],
};
window.naskoIcon = (name) => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'line-icon');
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', (window.NASKO_APPS[name] || ['', ''])[1]);
  svg.append(path);
  return svg;
};
