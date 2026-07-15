export const spotlightReportDateScope = {
  from: '2026-04-01',
  to: '2026-07-31',
};

export const reportTypes = [
  {
    value: 'spotlight_meeting_packet',
    label: 'Spotlight Meeting Packet',
    description: 'Spouse-readable April-July 2026 finance packet from the Spotlight modules.',
    defaultFilters: {
      packet: 'spotlight_apr_jul_2026',
    },
  },
  {
    value: 'tax_summary',
    label: 'Tax Report',
    description: 'Annual summary scaffold driven by report configuration.',
    defaultFilters: {
      tag: 'tax_report',
    },
  },
  {
    value: 'internet_summary',
    label: 'Internet Report',
    description: 'Utilities / Internet service - monthly trend + annual total.',
    defaultFilters: {
      category_id: 40,
    },
  },
];

function cloneFilters(filters) {
  return JSON.parse(JSON.stringify(filters ?? {}));
}

export function getReportTypeConfig(reportType) {
  return reportTypes.find((entry) => entry.value === reportType) ?? reportTypes[0];
}

export function getDefaultFilters(reportType) {
  return cloneFilters(getReportTypeConfig(reportType)?.defaultFilters);
}
