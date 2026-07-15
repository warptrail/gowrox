import styled from 'styled-components';
import { DateRangePicker } from './DateRangePicker';

const FilterCard = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.76);
  padding: ${({ $compact }) => ($compact ? '7px 10px' : '10px')};

  @media (max-width: 640px) {
    padding: ${({ $compact }) => ($compact ? '8px' : '10px')};
  }
`;

const CompactRow = styled.div`
  display: grid;
  grid-template-columns: minmax(240px, 1fr) auto;
  gap: 8px;
  align-items: center;

  @media (max-width: 560px) {
    grid-template-columns: minmax(0, 1fr);
  }
`;

const CompactSearch = styled.div`
  min-width: 0;
`;

const CompactActions = styled.div`
  display: inline-flex;
  justify-content: flex-end;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;

  @media (max-width: 640px) {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
`;

const Grid = styled.div`
  display: grid;
  grid-template-columns: repeat(16, minmax(0, 1fr));
  gap: 6px;

  @media (max-width: 1350px) {
    grid-template-columns: repeat(8, minmax(0, 1fr));
  }

  @media (max-width: 900px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  @media (max-width: 640px) {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
`;

const Field = styled.label`
  display: grid;
  gap: 3px;
  font-size: 10px;
  letter-spacing: 0.25px;
  color: ${({ theme }) => theme.colors.textMuted};
  min-width: 0;

  @media (max-width: 640px) {
    grid-column: 1 / -1 !important;
  }
`;

const DateRangeField = styled.div`
  grid-column: span 4;
  min-width: 0;

  @media (max-width: 1350px) {
    grid-column: span 4;
  }

  @media (max-width: 900px) {
    grid-column: span 2;
  }

  @media (max-width: 640px) {
    grid-column: span 1;
  }
`;

const FieldBody = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px;
  align-items: center;

  @media (max-width: 640px) {
    grid-template-columns: minmax(0, 1fr);
  }
`;

const Input = styled.input`
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 6px 9px;
  font-size: 12px;
  min-height: 38px;

  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
  }
`;

const Select = styled.select`
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 6px 9px;
  font-size: 12px;
  min-height: 38px;

  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
  }
`;

const CheckboxLabel = styled.label`
  min-height: 38px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textPrimary};

  @media (max-width: 640px) {
    grid-column: 1 / -1 !important;
  }
`;

const Actions = styled.div`
  margin-top: 8px;
  display: flex;
  justify-content: flex-end;
  gap: 6px;

  @media (max-width: 640px) {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
`;

const Button = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ $primary, theme }) =>
    $primary ? theme.colors.accent : theme.colors.backgroundElevated};
  color: ${({ $primary, theme }) => ($primary ? '#05211d' : theme.colors.textPrimary)};
  padding: 7px 10px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  cursor: pointer;

  @media (max-width: 640px) {
    width: 100%;
  }

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`;

const GhostButton = styled(Button)`
  background: ${({ $active, theme }) =>
    $active ? 'rgba(125, 211, 252, 0.14)' : theme.colors.backgroundElevated};
  color: ${({ $active, theme }) =>
    $active ? '#7dd3fc' : theme.colors.textPrimary};
  border-color: ${({ $active, theme }) =>
    $active ? '#38bdf8' : theme.colors.border};
  padding: 6px 8px;
  font-size: 11px;
  white-space: nowrap;
`;

const BrowserPanel = styled.section`
  margin-top: 8px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(9, 13, 19, 0.72);
  padding: 8px;
  display: grid;
  gap: 8px;
`;

const BrowserHeader = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
`;

const BrowserTitle = styled.div`
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const SortGroup = styled.div`
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
`;

const TagBubbleList = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
`;

const TagBubble = styled.button`
  border-radius: 999px;
  border: 1px solid ${({ $active, theme }) =>
    $active ? '#38bdf8' : theme.colors.border};
  background: ${({ $active, theme }) =>
    $active ? 'rgba(56, 189, 248, 0.14)' : theme.colors.backgroundElevated};
  color: ${({ $active, theme }) =>
    $active ? '#7dd3fc' : theme.colors.textPrimary};
  padding: 5px 9px;
  font-size: 11px;
  line-height: 1.2;
  cursor: pointer;
  display: inline-flex;
  gap: 6px;
  align-items: center;
`;

const TagCount = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
`;

const InlineStatus = styled.div`
  font-size: 12px;
  color: ${({ $error, theme }) =>
    $error ? theme.colors.negative : theme.colors.textMuted};
`;

function updateFilter(onDraftChange, key, value) {
  onDraftChange((prev) => ({
    ...prev,
    [key]: value,
  }));
}

export function TransactionsFilterBar({
  draftFilters,
  onDraftChange,
  onApply,
  onReset,
  accounts,
  taxonomyGroups,
  taxonomyCategories,
  isLoading,
  isTagBrowserOpen,
  onToggleTagBrowser,
  tagBrowserSort,
  onChangeTagBrowserSort,
  tagBubbleItems,
  selectedTagBubbleIds,
  onToggleTagBubble,
  onClearTagBubbles,
  isTagsLoading,
  tagsError,
  compact = false,
  onExpandCompact,
  onCollapseExpanded,
}) {
  const categorySuggestionId = 'category-filter-suggestions';

  if (compact) {
    return (
      <FilterCard $compact>
        <CompactRow>
          <CompactSearch>
            <Input
              value={draftFilters.description_contains}
              placeholder="Search transactions"
              aria-label="Search description"
              onChange={(event) => updateFilter(onDraftChange, 'description_contains', event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  onApply();
                }
              }}
            />
          </CompactSearch>

          <CompactActions>
            <Button type="button" $primary onClick={onApply} disabled={isLoading}>
              Apply
            </Button>
            <GhostButton type="button" onClick={onExpandCompact}>
              Filters
            </GhostButton>
            <Button type="button" onClick={onReset} disabled={isLoading}>
              Reset
            </Button>
          </CompactActions>
        </CompactRow>
      </FilterCard>
    );
  }

  return (
    <FilterCard>
      <Grid>
        <Field style={{ gridColumn: 'span 4' }}>
          Search description
          <Input
            value={draftFilters.description_contains}
            placeholder="merchant or text"
            onChange={(event) => updateFilter(onDraftChange, 'description_contains', event.target.value)}
          />
        </Field>

        <Field style={{ gridColumn: 'span 3' }}>
          Notes contains
          <Input
            value={draftFilters.notes_contains}
            onChange={(event) => updateFilter(onDraftChange, 'notes_contains', event.target.value)}
          />
        </Field>

        <DateRangeField>
          <DateRangePicker
            start={draftFilters.start}
            end={draftFilters.end}
            onChange={(nextRange) => {
              onDraftChange((prev) => ({
                ...prev,
                start: nextRange.start,
                end: nextRange.end,
              }));
            }}
          />
        </DateRangeField>

        <Field style={{ gridColumn: 'span 2' }}>
          Account
          <Select
            value={draftFilters.account}
            onChange={(event) => updateFilter(onDraftChange, 'account', event.target.value)}
          >
            <option value="">All</option>
            {accounts.map((account) => (
              <option key={account} value={account}>
                {account}
              </option>
            ))}
          </Select>
        </Field>

        <Field>
          Flow
          <Select
            value={draftFilters.flow}
            onChange={(event) => updateFilter(onDraftChange, 'flow', event.target.value)}
          >
            <option value="both">Both</option>
            <option value="inflow">Inflow</option>
            <option value="outflow">Outflow</option>
          </Select>
        </Field>

        <Field style={{ gridColumn: 'span 2' }}>
          Group filter
          <Select
            value={draftFilters.group_name}
            onChange={(event) => updateFilter(onDraftChange, 'group_name', event.target.value)}
          >
            <option value="">Any</option>
            {taxonomyGroups.map((group) => (
              <option key={group.group_id} value={group.group_name}>
                {group.group_name}
              </option>
            ))}
          </Select>
        </Field>

        <Field style={{ gridColumn: 'span 3' }}>
          Category filter
          <Input
            list={categorySuggestionId}
            value={draftFilters.category_query}
            placeholder="Type category"
            onChange={(event) => updateFilter(onDraftChange, 'category_query', event.target.value)}
          />
          <datalist id={categorySuggestionId}>
            {taxonomyCategories.map((category) => (
              <option
                key={category.category_id}
                value={`${category.group_name} / ${category.category_name}`}
              />
            ))}
          </datalist>
        </Field>

        <Field style={{ gridColumn: 'span 3' }}>
          Tag name
          <FieldBody>
            <Input
              value={draftFilters.tag}
              onChange={(event) => updateFilter(onDraftChange, 'tag', event.target.value)}
            />
            <GhostButton type="button" onClick={onToggleTagBrowser} $active={isTagBrowserOpen}>
              {isTagBrowserOpen ? 'Hide' : 'Browse'}
            </GhostButton>
          </FieldBody>
        </Field>

        <Field style={{ gridColumn: 'span 1' }}>
          Tag IDs
          <Input
            value={draftFilters.tag_ids}
            placeholder="12,17"
            onChange={(event) => updateFilter(onDraftChange, 'tag_ids', event.target.value)}
          />
        </Field>

        <Field style={{ gridColumn: 'span 1' }}>
          Tag match
          <Select
            value={draftFilters.tag_match}
            onChange={(event) => updateFilter(onDraftChange, 'tag_match', event.target.value)}
          >
            <option value="any">Any</option>
            <option value="all">All</option>
          </Select>
        </Field>

        <Field style={{ gridColumn: 'span 1' }}>
          Magnitude min
          <Input
            type="number"
            step="0.01"
            value={draftFilters.magnitude_min}
            onChange={(event) => updateFilter(onDraftChange, 'magnitude_min', event.target.value)}
          />
        </Field>

        <Field style={{ gridColumn: 'span 1' }}>
          Magnitude max
          <Input
            type="number"
            step="0.01"
            value={draftFilters.magnitude_max}
            onChange={(event) => updateFilter(onDraftChange, 'magnitude_max', event.target.value)}
          />
        </Field>

        <CheckboxLabel style={{ gridColumn: 'span 2' }}>
          <input
            type="checkbox"
            checked={draftFilters.include_transfers}
            onChange={(event) => updateFilter(onDraftChange, 'include_transfers', event.target.checked)}
          />
          Include transfers
        </CheckboxLabel>
      </Grid>

      {isTagBrowserOpen ? (
        <BrowserPanel>
          <BrowserHeader>
            <BrowserTitle>Available tags</BrowserTitle>
            <SortGroup>
              <GhostButton
                type="button"
                $active={tagBrowserSort === 'frequency'}
                onClick={() => onChangeTagBrowserSort('frequency')}
              >
                Frequency
              </GhostButton>
              <GhostButton
                type="button"
                $active={tagBrowserSort === 'alphabetical'}
                onClick={() => onChangeTagBrowserSort('alphabetical')}
              >
                Alphabetical
              </GhostButton>
              {selectedTagBubbleIds.length > 0 ? (
                <GhostButton type="button" onClick={onClearTagBubbles}>
                  Clear selected
                </GhostButton>
              ) : null}
            </SortGroup>
          </BrowserHeader>

          {tagsError ? <InlineStatus $error>{tagsError}</InlineStatus> : null}
          {isTagsLoading && !tagsError ? <InlineStatus>Loading tags…</InlineStatus> : null}
          {!isTagsLoading && !tagsError && tagBubbleItems.length === 0 ? (
            <InlineStatus>No tags available</InlineStatus>
          ) : null}

          {!isTagsLoading && !tagsError && tagBubbleItems.length > 0 ? (
            <TagBubbleList>
              {tagBubbleItems.map((tag) => (
                <TagBubble
                  key={tag.tag_id}
                  type="button"
                  $active={selectedTagBubbleIds.includes(tag.tag_id)}
                  onClick={() => onToggleTagBubble(tag.tag_id)}
                >
                  <span>{tag.tag_name}</span>
                  <TagCount>&middot; {tag.transaction_count}</TagCount>
                </TagBubble>
              ))}
            </TagBubbleList>
          ) : null}
        </BrowserPanel>
      ) : null}

      <Actions>
        {onCollapseExpanded ? (
          <GhostButton type="button" onClick={onCollapseExpanded}>
            Minimize
          </GhostButton>
        ) : null}
        <Button type="button" onClick={onReset} disabled={isLoading}>
          Reset
        </Button>
        <Button type="button" $primary onClick={onApply} disabled={isLoading}>
          Apply filters
        </Button>
      </Actions>
    </FilterCard>
  );
}
