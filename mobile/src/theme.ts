// Colours, spacing and type sizes, in one place so every screen looks the same.

export const colors = {
  background: '#F6F4F1',
  surface: '#FFFFFF',
  text: '#1D2024',
  muted: '#62666D',
  border: '#E3E0DB',
  primary: '#1F6F66', // a deep teal: "dew"
  primarySoft: '#E3F1EE',
  onPrimary: '#FFFFFF',
  // Flag severities and states. Each pairs a strong text colour with a soft background.
  warning: '#B42318',
  warningSoft: '#FEF1EF',
  caution: '#A15C07',
  cautionSoft: '#FEF7E6',
  info: '#1F5FB0',
  infoSoft: '#EEF4FC',
  ok: '#16794C',
  okSoft: '#E9F7EF',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };

export const radius = { sm: 8, md: 12, lg: 16, pill: 999 };

export const type = {
  small: 13,
  body: 15,
  label: 14,
  title: 17,
  heading: 22,
  display: 28,
};
