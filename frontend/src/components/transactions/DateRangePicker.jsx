import { useEffect, useMemo, useState } from 'react';
import styled from 'styled-components';

const MONTH_NAMES = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

const MONTH_LOOKUP = new Map(
  [
    ['jan', 1],
    ['january', 1],
    ['feb', 2],
    ['february', 2],
    ['mar', 3],
    ['march', 3],
    ['apr', 4],
    ['april', 4],
    ['may', 5],
    ['jun', 6],
    ['june', 6],
    ['jul', 7],
    ['july', 7],
    ['aug', 8],
    ['august', 8],
    ['sep', 9],
    ['sept', 9],
    ['september', 9],
    ['oct', 10],
    ['october', 10],
    ['nov', 11],
    ['november', 11],
    ['dec', 12],
    ['december', 12],
  ],
);

const WEEKDAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
const CUSTOM_RANGES_STORAGE_KEY = 'gowrox.finance.transactionDateRanges.v1';
const MAX_SAVED_RANGES = 12;

const Shell = styled.div`
  position: relative;
  display: grid;
  gap: 3px;
  min-width: 0;
`;

const Label = styled.div`
  font-size: 10px;
  letter-spacing: 0.25px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Trigger = styled.button`
  min-height: 38px;
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) =>
    $active ? theme.colors.accent : theme.colors.border};
  background:
    linear-gradient(135deg, rgba(45, 212, 191, 0.13), transparent 34%),
    ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 6px 9px;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  text-align: left;
  cursor: pointer;

  &:focus-visible {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
    box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.18);
  }
`;

const TriggerIcon = styled.span`
  width: 18px;
  height: 18px;
  border-radius: 5px;
  border: 1px solid rgba(45, 212, 191, 0.45);
  color: ${({ theme }) => theme.colors.accent};
  display: inline-grid;
  place-items: center;
  font-size: 11px;
  line-height: 1;
`;

const TriggerText = styled.span`
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const TriggerMeta = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
`;

const Popover = styled.div`
  position: absolute;
  z-index: 20;
  top: calc(100% + 8px);
  left: 0;
  width: min(360px, calc(100vw - 48px));
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(12, 17, 25, 0.98);
  box-shadow: ${({ theme }) => theme.shadow.panel};
  padding: 10px;
  display: grid;
  gap: 10px;
`;

const QuickRow = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
`;

const QuickButton = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) =>
    $active ? theme.colors.accent : theme.colors.border};
  background: ${({ $active, theme }) =>
    $active ? 'rgba(45, 212, 191, 0.16)' : theme.colors.backgroundElevated};
  color: ${({ $active, theme }) =>
    $active ? theme.colors.accent : theme.colors.textPrimary};
  padding: 6px 8px;
  font-size: 11px;
  cursor: pointer;

  &:disabled {
    opacity: 0.45;
    cursor: default;
  }
`;

const SavedRangeChip = styled.div`
  display: inline-grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  max-width: 150px;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) =>
    $active ? theme.colors.accent : theme.colors.border};
  background: ${({ $active, theme }) =>
    $active ? 'rgba(45, 212, 191, 0.16)' : theme.colors.backgroundElevated};
  overflow: hidden;
`;

const SavedRangeButton = styled.button`
  min-width: 0;
  border: 0;
  background: transparent;
  color: ${({ $active, theme }) =>
    $active ? theme.colors.accent : theme.colors.textPrimary};
  padding: 6px 4px 6px 8px;
  font-size: 11px;
  text-align: left;
  cursor: pointer;
`;

const SavedRangeLabel = styled.span`
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const RemoveButton = styled.button`
  align-self: stretch;
  border: 0;
  border-left: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 0 7px;
  font-size: 11px;
  cursor: pointer;

  &:hover {
    color: ${({ theme }) => theme.colors.negative};
  }
`;

const SaveRow = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px;
`;

const SaveInput = styled.input`
  width: 100%;
  min-height: 30px;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 5px 8px;
  font-size: 11px;

  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
  }
`;

const MonthPanel = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(16, 20, 29, 0.78);
  padding: 8px;
`;

const MonthHeader = styled.div`
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 30px;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
`;

const MonthTitle = styled.div`
  text-align: center;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 12px;
  font-weight: 700;
`;

const NavButton = styled.button`
  width: 30px;
  height: 28px;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  cursor: pointer;
`;

const DayGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 3px;
`;

const Weekday = styled.div`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  text-align: center;
  padding: 3px 0;
`;

const DayButton = styled.button`
  min-width: 0;
  aspect-ratio: 1;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $selected, $inRange, theme }) => {
    if ($selected) {
      return theme.colors.accent;
    }
    if ($inRange) {
      return 'rgba(45, 212, 191, 0.24)';
    }
    return 'transparent';
  }};
  background: ${({ $selected, $inRange, theme }) => {
    if ($selected) {
      return theme.colors.accent;
    }
    if ($inRange) {
      return 'rgba(45, 212, 191, 0.13)';
    }
    return 'transparent';
  }};
  color: ${({ $selected, $muted, theme }) => {
    if ($selected) {
      return '#05211d';
    }
    if ($muted) {
      return theme.colors.textMuted;
    }
    return theme.colors.textPrimary;
  }};
  font-size: 11px;
  cursor: pointer;

  &:hover {
    border-color: ${({ theme }) => theme.colors.accent};
  }
`;

const Footer = styled.div`
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
`;

const Status = styled.div`
  min-height: 16px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
`;

function normalizeYear(year) {
  if (!Number.isFinite(year)) {
    return NaN;
  }
  return year >= 0 && year < 100 ? 2000 + year : year;
}

function pad2(value) {
  return String(value).padStart(2, '0');
}

function isValidDateParts(year, month, day) {
  if (!Number.isInteger(year) || !Number.isInteger(month) || !Number.isInteger(day)) {
    return false;
  }
  if (year < 1000 || month < 1 || month > 12 || day < 1) {
    return false;
  }
  return day <= new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function toIsoDate(year, month, day) {
  const normalizedYear = normalizeYear(year);
  if (!isValidDateParts(normalizedYear, month, day)) {
    return '';
  }
  return `${normalizedYear}-${pad2(month)}-${pad2(day)}`;
}

function parseIsoParts(value) {
  const match = /^(\d{1,4})-(\d{1,2})-(\d{1,2})$/.exec(String(value || '').trim());
  if (!match) {
    return null;
  }
  return {
    year: normalizeYear(Number.parseInt(match[1], 10)),
    month: Number.parseInt(match[2], 10),
    day: Number.parseInt(match[3], 10),
  };
}

function parseFlexibleDate(value) {
  const text = String(value || '').trim();
  if (!text) {
    return '';
  }

  const isoParts = parseIsoParts(text);
  if (isoParts) {
    return toIsoDate(isoParts.year, isoParts.month, isoParts.day);
  }

  const numericMatch = /^(\d{1,2})[./-](\d{1,2})[./-](\d{1,4})$/.exec(text);
  if (numericMatch) {
    return toIsoDate(
      Number.parseInt(numericMatch[3], 10),
      Number.parseInt(numericMatch[1], 10),
      Number.parseInt(numericMatch[2], 10),
    );
  }

  const monthNameMatch = /^([a-z]+)\s+(\d{1,2})(?:\s+|\s*,\s*)(\d{1,4})$/i.exec(
    text.replace(/\./g, ''),
  );
  if (monthNameMatch) {
    const month = MONTH_LOOKUP.get(monthNameMatch[1].toLowerCase());
    return toIsoDate(
      Number.parseInt(monthNameMatch[3], 10),
      month,
      Number.parseInt(monthNameMatch[2], 10),
    );
  }

  return null;
}

function isoToParts(value) {
  const parts = parseIsoParts(value);
  if (!parts || !isValidDateParts(parts.year, parts.month, parts.day)) {
    return null;
  }
  return parts;
}

function formatSummary(start, end) {
  const startParts = isoToParts(start);
  const endParts = isoToParts(end);
  if (startParts && endParts) {
    return `${MONTH_NAMES[startParts.month - 1]} ${startParts.day}, ${startParts.year} - ${
      MONTH_NAMES[endParts.month - 1]
    } ${endParts.day}, ${endParts.year}`;
  }
  if (startParts) {
    return `From ${MONTH_NAMES[startParts.month - 1]} ${startParts.day}, ${startParts.year}`;
  }
  if (endParts) {
    return `Through ${MONTH_NAMES[endParts.month - 1]} ${endParts.day}, ${endParts.year}`;
  }
  return 'Any dates';
}

function todayIso() {
  const today = new Date();
  return toIsoDate(today.getFullYear(), today.getMonth() + 1, today.getDate());
}

function addDays(value, amount) {
  const parts = isoToParts(value);
  if (!parts) {
    return '';
  }
  const date = new Date(Date.UTC(parts.year, parts.month - 1, parts.day + amount));
  return toIsoDate(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate());
}

function addMonths(monthCursor, amount) {
  const date = new Date(Date.UTC(monthCursor.year, monthCursor.month - 1 + amount, 1));
  return {
    year: date.getUTCFullYear(),
    month: date.getUTCMonth() + 1,
  };
}

function getMonthMatrix(year, month) {
  const firstDay = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const daysInCurrentMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const daysInPreviousMonth = new Date(Date.UTC(year, month - 1, 0)).getUTCDate();
  const cells = [];

  for (let index = firstDay - 1; index >= 0; index -= 1) {
    const date = new Date(Date.UTC(year, month - 2, daysInPreviousMonth - index));
    cells.push({
      iso: toIsoDate(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate()),
      day: date.getUTCDate(),
      muted: true,
    });
  }

  for (let day = 1; day <= daysInCurrentMonth; day += 1) {
    cells.push({
      iso: toIsoDate(year, month, day),
      day,
      muted: false,
    });
  }

  while (cells.length % 7 !== 0 || cells.length < 42) {
    const last = isoToParts(cells[cells.length - 1].iso);
    const next = new Date(Date.UTC(last.year, last.month - 1, last.day + 1));
    cells.push({
      iso: toIsoDate(next.getUTCFullYear(), next.getUTCMonth() + 1, next.getUTCDate()),
      day: next.getUTCDate(),
      muted: true,
    });
  }

  return cells;
}

function getPresetRange(key) {
  const today = todayIso();
  const todayParts = isoToParts(today);

  if (key === 'month') {
    return {
      start: toIsoDate(todayParts.year, todayParts.month, 1),
      end: today,
    };
  }

  if (key === 'last30') {
    return {
      start: addDays(today, -29),
      end: today,
    };
  }

  if (key === 'last90') {
    return {
      start: addDays(today, -89),
      end: today,
    };
  }

  if (key === 'year') {
    return {
      start: toIsoDate(todayParts.year, 1, 1),
      end: today,
    };
  }

  return {
    start: '',
    end: '',
  };
}

function normalizeStoredDate(value) {
  const parsed = parseFlexibleDate(value);
  return parsed || '';
}

function normalizeSavedRange(rawRange) {
  const start = normalizeStoredDate(rawRange?.start);
  const end = normalizeStoredDate(rawRange?.end);
  if (!start || !end) {
    return null;
  }

  const rangeStart = start <= end ? start : end;
  const rangeEnd = start <= end ? end : start;
  const label = String(rawRange?.label || formatSummary(rangeStart, rangeEnd)).trim();

  return {
    id: String(rawRange?.id || `${rangeStart}:${rangeEnd}`),
    label: label.slice(0, 36) || formatSummary(rangeStart, rangeEnd),
    start: rangeStart,
    end: rangeEnd,
  };
}

function readSavedRanges() {
  try {
    const raw = window.localStorage.getItem(CUSTOM_RANGES_STORAGE_KEY);
    const parsed = JSON.parse(raw || '[]');
    if (!Array.isArray(parsed)) {
      return [];
    }

    const seen = new Set();
    return parsed
      .map(normalizeSavedRange)
      .filter(Boolean)
      .filter((range) => {
        const key = `${range.start}:${range.end}:${range.label}`;
        if (seen.has(key)) {
          return false;
        }
        seen.add(key);
        return true;
      })
      .slice(0, MAX_SAVED_RANGES);
  } catch {
    return [];
  }
}

function writeSavedRanges(ranges) {
  try {
    window.localStorage.setItem(CUSTOM_RANGES_STORAGE_KEY, JSON.stringify(ranges));
  } catch {
    // Local storage can be unavailable in private or locked-down contexts.
  }
}

function getCursorFromDate(value) {
  const parts = isoToParts(value || todayIso());
  return {
    year: parts.year,
    month: parts.month,
  };
}

function MonthCalendar({ cursor, start, end, onShift, onSelect }) {
  const days = useMemo(() => getMonthMatrix(cursor.year, cursor.month), [cursor]);

  return (
    <MonthPanel>
      <MonthHeader>
        <NavButton
          type="button"
          aria-label="Previous month"
          onClick={() => onShift(-1)}
        >
          &lt;
        </NavButton>
        <MonthTitle>
          {MONTH_NAMES[cursor.month - 1]} {cursor.year}
        </MonthTitle>
        <NavButton
          type="button"
          aria-label="Next month"
          onClick={() => onShift(1)}
        >
          &gt;
        </NavButton>
      </MonthHeader>
      <DayGrid>
        {WEEKDAYS.map((weekday, index) => (
          <Weekday key={`${weekday}-${index}`}>{weekday}</Weekday>
        ))}
        {days.map((day) => {
          const selected = day.iso === start || day.iso === end;
          const inRange = Boolean(start && end && day.iso > start && day.iso < end);
          return (
            <DayButton
              key={day.iso}
              type="button"
              $selected={selected}
              $inRange={inRange}
              $muted={day.muted}
              onClick={() => onSelect(day.iso)}
            >
              {day.day}
            </DayButton>
          );
        })}
      </DayGrid>
    </MonthPanel>
  );
}

export function DateRangePicker({ start, end, onChange }) {
  const [isOpen, setIsOpen] = useState(false);
  const [saveName, setSaveName] = useState('');
  const [savedRanges, setSavedRanges] = useState(readSavedRanges);
  const normalizedStart = normalizeStoredDate(start);
  const normalizedEnd = normalizeStoredDate(end);
  const summary = formatSummary(normalizedStart, normalizedEnd);
  const [monthCursor, setMonthCursor] = useState(() =>
    getCursorFromDate(normalizedStart || normalizedEnd),
  );

  useEffect(() => {
    if (normalizedStart !== start || normalizedEnd !== end) {
      onChange({ start: normalizedStart, end: normalizedEnd });
    }
  }, [end, normalizedEnd, normalizedStart, onChange, start]);

  function handleDaySelect(iso) {
    if (!normalizedStart || normalizedEnd) {
      setMonthCursor(getCursorFromDate(iso));
      onChange({ start: iso, end: '' });
      return;
    }

    if (iso < normalizedStart) {
      onChange({ start: iso, end: normalizedStart });
      return;
    }

    onChange({ start: normalizedStart, end: iso });
  }

  function applyPreset(key) {
    const next = getPresetRange(key);
    if (next.start || next.end) {
      setMonthCursor(getCursorFromDate(next.start || next.end));
    }
    onChange(next);
  }

  function applySavedRange(range) {
    setMonthCursor(getCursorFromDate(range.start));
    onChange({
      start: range.start,
      end: range.end,
    });
  }

  function persistSavedRanges(nextRanges) {
    const normalized = nextRanges
      .map(normalizeSavedRange)
      .filter(Boolean)
      .slice(0, MAX_SAVED_RANGES);
    setSavedRanges(normalized);
    writeSavedRanges(normalized);
  }

  function saveCurrentRange() {
    if (!normalizedStart || !normalizedEnd) {
      return;
    }

    const nextRange = normalizeSavedRange({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      label: saveName.trim() || summary,
      start: normalizedStart,
      end: normalizedEnd,
    });

    const nextRanges = [
      nextRange,
      ...savedRanges.filter(
        (range) =>
          !(
            range.start === nextRange.start &&
            range.end === nextRange.end &&
            range.label.toLowerCase() === nextRange.label.toLowerCase()
          ),
      ),
    ];

    persistSavedRanges(nextRanges);
    setSaveName('');
  }

  function removeSavedRange(rangeId) {
    persistSavedRanges(savedRanges.filter((range) => range.id !== rangeId));
  }

  const activePreset = [
    ['month', 'This month'],
    ['last30', 'Last 30'],
    ['last90', 'Last 90'],
    ['year', 'YTD'],
  ].find(([key]) => {
    const range = getPresetRange(key);
    return range.start === normalizedStart && range.end === normalizedEnd;
  })?.[0];
  const activeSavedRangeId = savedRanges.find(
    (range) => range.start === normalizedStart && range.end === normalizedEnd,
  )?.id;
  const canSaveCurrentRange = Boolean(normalizedStart && normalizedEnd);

  return (
    <Shell>
      <Label>Date range</Label>
      <Trigger
        type="button"
        $active={isOpen}
        onClick={() => {
          if (!isOpen) {
            setMonthCursor(getCursorFromDate(normalizedStart || normalizedEnd));
          }
          setIsOpen((current) => !current);
        }}
        aria-expanded={isOpen}
      >
        <TriggerIcon aria-hidden="true">[]</TriggerIcon>
        <TriggerText>{summary}</TriggerText>
        <TriggerMeta>{isOpen ? 'Close' : 'Edit'}</TriggerMeta>
      </Trigger>

      {isOpen ? (
        <Popover>
          <QuickRow>
            {[
              ['month', 'This month'],
              ['last30', 'Last 30'],
              ['last90', 'Last 90'],
              ['year', 'YTD'],
            ].map(([key, label]) => (
              <QuickButton
                key={key}
                type="button"
                $active={activePreset === key}
                onClick={() => applyPreset(key)}
              >
                {label}
              </QuickButton>
            ))}
            <QuickButton
              type="button"
              $active={!normalizedStart && !normalizedEnd}
              onClick={() => applyPreset('clear')}
            >
              Clear
            </QuickButton>
          </QuickRow>

          {savedRanges.length > 0 ? (
            <QuickRow>
              {savedRanges.map((range) => (
                <SavedRangeChip
                  key={range.id}
                  $active={activeSavedRangeId === range.id}
                >
                  <SavedRangeButton
                    type="button"
                    $active={activeSavedRangeId === range.id}
                    onClick={() => applySavedRange(range)}
                    title={formatSummary(range.start, range.end)}
                  >
                    <SavedRangeLabel>{range.label}</SavedRangeLabel>
                  </SavedRangeButton>
                  <RemoveButton
                    type="button"
                    aria-label={`Remove ${range.label}`}
                    onClick={() => removeSavedRange(range.id)}
                  >
                    x
                  </RemoveButton>
                </SavedRangeChip>
              ))}
            </QuickRow>
          ) : null}

          <SaveRow>
            <SaveInput
              value={saveName}
              placeholder="Range name"
              disabled={!canSaveCurrentRange}
              onChange={(event) => setSaveName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  saveCurrentRange();
                }
              }}
            />
            <QuickButton
              type="button"
              disabled={!canSaveCurrentRange}
              onClick={saveCurrentRange}
            >
              Save
            </QuickButton>
          </SaveRow>

          <MonthCalendar
            cursor={monthCursor}
            start={normalizedStart}
            end={normalizedEnd}
            onShift={(amount) => setMonthCursor((current) => addMonths(current, amount))}
            onSelect={handleDaySelect}
          />

          <Footer>
            <Status>{summary}</Status>
            <QuickButton type="button" onClick={() => setIsOpen(false)}>
              Done
            </QuickButton>
          </Footer>
        </Popover>
      ) : null}
    </Shell>
  );
}
