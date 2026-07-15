import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import styled from 'styled-components';
import {
  createTaxonomyCategory,
  deleteTaxonomyCategory,
  listTaxonomyGroups,
  moveTaxonomyCategory,
  renameTaxonomyCategory,
  setTaxonomyCategoryTransferFlag,
} from '../api/taxonomy';
import {
  deleteTransactionDescriptionAlias,
  listTransactionDescriptionAliases,
  upsertTransactionDescriptionAlias,
} from '../api/transactions';
import { useToast } from '../components/common/ToastProvider';
import { usePrivacyMode } from '../privacy/PrivacyModeContext';

const Page = styled.section`
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 16px;
  overflow: hidden;

  @media (max-width: 760px) {
    height: auto;
    overflow: visible;
  }
`;

const Header = styled.header`
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;

  @media (max-width: 760px) {
    align-items: flex-start;
    flex-direction: column;
  }
`;

const HeaderCopy = styled.div`
  display: grid;
  gap: 5px;
`;

const Title = styled.h2`
  margin: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 22px;
  line-height: 1.15;
`;

const Description = styled.p`
  max-width: 640px;
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
  line-height: 1.5;
`;

const HeaderStats = styled.div`
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;

  @media (max-width: 760px) {
    justify-content: flex-start;
  }
`;

const StatPill = styled.span`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 999px;
  background: rgba(16, 20, 29, 0.72);
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 6px 9px;
  font-size: 11px;
  font-weight: 800;
`;

const Workspace = styled.section`
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(230px, 0.32fr) minmax(0, 1fr);
  gap: 14px;
  overflow: hidden;

  @media (max-width: 1020px) {
    grid-template-columns: 1fr;
    overflow: visible;
  }
`;

const ModuleRail = styled.aside`
  min-height: 0;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.78);
  overflow: hidden;
`;

const RailHeader = styled.div`
  padding: 12px 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: rgba(9, 11, 16, 0.34);
`;

const RailTitle = styled.h3`
  margin: 0;
  color: ${({ theme }) => theme.colors.accent};
  font-size: 10px;
  font-weight: 900;
  letter-spacing: 0.08em;
  text-transform: uppercase;
`;

const ModuleList = styled.div`
  display: grid;
  gap: 6px;
  padding: 10px;
`;

const ModuleButton = styled.button`
  width: 100%;
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : theme.colors.borderSoft)};
  border-radius: ${({ theme }) => theme.radius.md};
  background: ${({ $active }) => ($active ? 'rgba(45, 212, 191, 0.13)' : 'rgba(9, 11, 16, 0.32)')};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 11px;
  text-align: left;
  cursor: pointer;
  display: grid;
  gap: 5px;
  transition:
    border-color 120ms ease,
    background 120ms ease,
    color 120ms ease;

  &:hover {
    border-color: ${({ theme }) => theme.colors.border};
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const ModuleButtonTitle = styled.span`
  color: inherit;
  font-size: 12px;
  font-weight: 850;
`;

const ModuleButtonMeta = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
  line-height: 1.35;
`;

const Content = styled.section`
  min-height: 0;
  display: grid;
  grid-template-rows: ${({ $fill }) => ($fill ? 'minmax(0, 1fr)' : 'auto')};
  gap: 14px;
  align-content: start;
  overflow: hidden;

  @media (max-width: 760px) {
    overflow: visible;
  }
`;

const PreferencePanel = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.78);
  padding: 14px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;

  @media (max-width: 760px) {
    grid-template-columns: 1fr;
  }
`;

const PreferenceTitle = styled.h3`
  margin: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 14px;
`;

const PreferenceCopy = styled.p`
  margin: 5px 0 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
  line-height: 1.5;
`;

const ToggleButton = styled.button`
  min-width: 104px;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : theme.colors.border)};
  background: ${({ $active, theme }) => ($active ? theme.colors.accentMuted : theme.colors.backgroundElevated)};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 9px 11px;
  font-size: 12px;
  font-weight: 800;
  cursor: pointer;
`;

const Panel = styled.section`
  min-height: 0;
  overflow: hidden;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.76);
  display: grid;
  grid-template-rows: ${({ $compact }) => ($compact ? 'auto auto auto' : 'auto auto minmax(0, 1fr)')};

  @media (max-width: 760px) {
    overflow: visible;
  }
`;

const PanelHeader = styled.div`
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  padding: 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};

  @media (max-width: 760px) {
    flex-direction: column;
  }
`;

const PanelTitleGroup = styled.div`
  display: grid;
  gap: 5px;
`;

const PanelTitle = styled.h3`
  margin: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 14px;
`;

const PanelDescription = styled.p`
  max-width: 650px;
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
  line-height: 1.5;
`;

const PanelBadge = styled.span`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 999px;
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: #7dd3fc;
  padding: 6px 9px;
  font-size: 11px;
  font-weight: 850;
  white-space: nowrap;
`;

const TableHeader = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(260px, 0.95fr) 74px 142px;
  gap: 12px;
  padding: 9px 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  font-weight: 800;
  text-transform: uppercase;

  @media (max-width: 980px) {
    display: none;
  }
`;

const RowList = styled.div`
  min-height: 0;
  overflow-y: auto;

  @media (max-width: 760px) {
    overflow: visible;
  }
`;

const AliasRow = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(260px, 0.95fr) 74px 142px;
  gap: 12px;
  align-items: center;
  padding: 12px 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};

  @media (max-width: 980px) {
    grid-template-columns: 1fr;
  }
`;

const Original = styled.div`
  min-width: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 12px;
  line-height: 1.35;
  font-weight: 650;
  word-break: break-word;
`;

const Count = styled.span`
  color: #7dd3fc;
  font-size: 12px;
  font-weight: 800;
`;

const Input = styled.input`
  width: 100%;
  min-width: 0;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 8px 9px;
  font-size: 12px;

  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
    box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.12);
  }
`;

const Actions = styled.div`
  display: flex;
  gap: 6px;
  flex-wrap: wrap;

  @media (max-width: 980px) {
    justify-content: flex-start;
  }
`;

const Button = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid
    ${({ $danger, $warning, theme }) => {
      if ($danger) {
        return 'rgba(249, 115, 115, 0.62)';
      }
      if ($warning) {
        return 'rgba(245, 158, 11, 0.62)';
      }
      return theme.colors.border;
    }};
  background: ${({ $danger, $primary, $warning, theme }) => {
    if ($danger) {
      return 'rgba(249, 115, 115, 0.16)';
    }
    if ($warning) {
      return 'rgba(245, 158, 11, 0.16)';
    }
    return $primary ? theme.colors.accent : theme.colors.backgroundElevated;
  }};
  color: ${({ $danger, $primary, $warning, theme }) => {
    if ($danger) {
      return '#fecaca';
    }
    if ($warning) {
      return '#fde68a';
    }
    return $primary ? '#03231e' : theme.colors.textPrimary;
  }};
  padding: 7px 9px;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`;

const Empty = styled.div`
  margin: 14px;
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.md};
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 16px;
  font-size: 13px;
`;

const ComingSoon = styled.section`
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(9, 11, 16, 0.36);
  padding: 14px;
  color: ${({ theme }) => theme.colors.textMuted};
  display: grid;
  gap: 6px;
`;

const ComingSoonTitle = styled.h3`
  margin: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 13px;
`;

const ComingSoonCopy = styled.p`
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
`;

const CategoryEditorLayout = styled.div`
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(190px, 0.28fr) minmax(0, 1fr);
  overflow: hidden;

  @media (max-width: 900px) {
    grid-template-columns: 1fr;
    overflow: visible;
  }
`;

const GroupRail = styled.div`
  min-height: 0;
  border-right: 1px solid ${({ theme }) => theme.colors.borderSoft};
  padding: 10px;
  overflow-y: auto;

  @media (max-width: 900px) {
    border-right: none;
    border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
    overflow: visible;
  }
`;

const GroupButton = styled.button`
  width: 100%;
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : theme.colors.borderSoft)};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $active, theme }) => ($active ? theme.colors.accentMuted : theme.colors.backgroundElevated)};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 9px 10px;
  text-align: left;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  font-size: 12px;
  font-weight: 800;

  & + & {
    margin-top: 6px;
  }
`;

const CategoryBody = styled.div`
  min-height: 0;
  display: grid;
  grid-template-rows: auto auto minmax(0, 1fr);
  overflow: hidden;

  @media (max-width: 760px) {
    overflow: visible;
  }
`;

const ActiveGroupHeader = styled.div`
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  padding: 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: rgba(9, 11, 16, 0.24);

  @media (max-width: 980px) {
    flex-direction: column;
  }
`;

const ActiveGroupTitle = styled.h4`
  margin: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 16px;
  line-height: 1.25;
`;

const ActiveGroupMeta = styled.div`
  margin-top: 4px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
`;

const SortControls = styled.div`
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: ${({ theme }) => theme.colors.backgroundElevated};
`;

const SortButton = styled.button`
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : 'transparent')};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $active, theme }) => ($active ? theme.colors.accentMuted : 'transparent')};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 6px 8px;
  font-size: 11px;
  font-weight: 850;
  cursor: pointer;
`;

const CreateBar = styled.form`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 8px;
  align-items: center;
  padding: 12px 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};

  @media (max-width: 760px) {
    grid-template-columns: 1fr;
  }
`;

const CheckboxLabel = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
`;

const Checkbox = styled.input`
  width: 14px;
  height: 14px;
  accent-color: ${({ theme }) => theme.colors.accent};
`;

const CategoryList = styled.div`
  min-height: 0;
  overflow-y: auto;

  @media (max-width: 760px) {
    overflow: visible;
  }
`;

const CategoryRow = styled.div`
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) auto minmax(190px, auto);
  gap: 8px;
  align-items: center;
  padding: 10px 14px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: ${({ $dirty }) => ($dirty ? 'rgba(45, 212, 191, 0.055)' : 'transparent')};

  @media (max-width: 1100px) {
    grid-template-columns: 1fr;
  }
`;

const TreeStem = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 15px;
  line-height: 1;

  @media (max-width: 1100px) {
    display: none;
  }
`;

const MovePanel = styled.div`
  grid-column: 2 / -1;
  display: ${({ $open }) => ($open ? 'grid' : 'none')};
  grid-template-columns: minmax(160px, 240px) auto;
  gap: 8px;
  align-items: center;
  padding: 0 0 4px;

  @media (max-width: 1100px) {
    grid-column: 1;
    grid-template-columns: 1fr;
  }
`;

const Select = styled.select`
  width: 100%;
  min-width: 0;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 8px 9px;
  font-size: 12px;

  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
    box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.12);
  }
`;

function AliasEditorRow({ alias, isBusy, onSave, onDelete }) {
  const [draft, setDraft] = useState(alias.custom_description);

  const normalizedDraft = draft.trim();
  const isDirty = normalizedDraft && normalizedDraft !== alias.custom_description;

  return (
    <AliasRow>
      <Original>{alias.original_description}</Original>
      <Input
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        aria-label={`Custom name for ${alias.original_description}`}
      />
      <Count>{alias.transaction_count}</Count>
      <Actions>
        <Button
          type="button"
          $primary
          disabled={isBusy || !isDirty}
          onClick={() => onSave(alias.original_description, normalizedDraft)}
        >
          Save
        </Button>
        <Button
          type="button"
          disabled={isBusy}
          onClick={() => onDelete(alias.original_description)}
        >
          Clear
        </Button>
      </Actions>
    </AliasRow>
  );
}

function CategoryEditorRow({ category, groups, isBusy, onRename, onMove, onTransferChange, onDelete }) {
  const [nameDraft, setNameDraft] = useState(category.category_name);
  const [savedName, setSavedName] = useState(category.category_name);
  const [moveOpen, setMoveOpen] = useState(false);
  const [moveGroupDraft, setMoveGroupDraft] = useState(String(category.group_id));

  const normalizedName = nameDraft.trim();
  const nameChanged = normalizedName && normalizedName !== savedName;
  const selectedMoveGroupId = Number(moveGroupDraft);
  const canMove = Number.isFinite(selectedMoveGroupId) && selectedMoveGroupId !== category.group_id;
  const currentGroup = groups.find((group) => group.group_id === category.group_id);
  const saveRename = async () => {
    const renamed = await onRename(category.category_id, normalizedName);
    if (renamed) {
      setSavedName(normalizedName);
      setNameDraft(normalizedName);
    }
  };

  return (
    <CategoryRow $dirty={Boolean(nameChanged)}>
      <TreeStem>├</TreeStem>
      <Input
        value={nameDraft}
        onChange={(event) => setNameDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && nameChanged && !isBusy) {
            event.preventDefault();
            saveRename();
          }
        }}
        aria-label={`Category name for ${category.category_name}`}
      />
      <CheckboxLabel>
        <Checkbox
          type="checkbox"
          checked={category.is_transfer}
          disabled={isBusy}
          onChange={(event) => onTransferChange(category.category_id, event.target.checked)}
        />
        transfer
      </CheckboxLabel>
      <Actions>
        {nameChanged ? (
          <Button
            type="button"
            $primary
            disabled={isBusy}
            onClick={saveRename}
          >
            Save
          </Button>
        ) : null}
        <Button
          type="button"
          $warning
          disabled={isBusy}
          onClick={() => setMoveOpen((open) => !open)}
        >
          Move...
        </Button>
        <Button type="button" $danger disabled={isBusy} onClick={() => onDelete(category.category_id)}>
          Delete
        </Button>
      </Actions>
      <MovePanel $open={moveOpen}>
        <Select
          value={moveGroupDraft}
          aria-label={`Move ${category.category_name} from ${currentGroup?.group_name || 'current group'}`}
          onChange={(event) => setMoveGroupDraft(event.target.value)}
        >
          {groups.map((group) => (
            <option key={group.group_id} value={group.group_id}>
              {group.group_name}
            </option>
          ))}
        </Select>
        <Button
          type="button"
          $primary
          disabled={isBusy || !canMove}
          onClick={() => onMove(category.category_id, selectedMoveGroupId)}
        >
          Move category
        </Button>
      </MovePanel>
    </CategoryRow>
  );
}

function CategorySettingsModule({
  groups,
  activeGroup,
  activeGroupId,
  categorySort,
  busyKey,
  draftName,
  draftTransfer,
  taxonomyQuery,
  onSelectGroup,
  onCategorySortChange,
  onDraftNameChange,
  onDraftTransferChange,
  onCreate,
  onRename,
  onMove,
  onTransferChange,
  onDelete,
}) {
  if (taxonomyQuery.isError) {
    return <Empty>{taxonomyQuery.error?.message || 'Unable to load categories.'}</Empty>;
  }

  if (taxonomyQuery.isLoading) {
    return <Empty>Loading category groups...</Empty>;
  }

  if (!activeGroup) {
    return <Empty>No taxonomy groups are available.</Empty>;
  }

  const categoryCreatedTime = (category) => {
    const time = Date.parse(category.created_at || '');
    return Number.isFinite(time) ? time : 0;
  };

  const sortedCategories = [...activeGroup.categories].sort((left, right) => {
    if (categorySort === 'created_desc') {
      return (
        categoryCreatedTime(right) - categoryCreatedTime(left) ||
        left.category_name.localeCompare(right.category_name)
      );
    }
    if (categorySort === 'created_asc') {
      return (
        categoryCreatedTime(left) - categoryCreatedTime(right) ||
        left.category_name.localeCompare(right.category_name)
      );
    }
    return left.category_name.localeCompare(right.category_name);
  });

  return (
    <CategoryEditorLayout>
      <GroupRail aria-label="Read-only category groups">
        {groups.map((group) => (
          <GroupButton
            type="button"
            key={group.group_id}
            $active={group.group_id === activeGroupId}
            aria-pressed={group.group_id === activeGroupId}
            onClick={() => onSelectGroup(group.group_id)}
          >
            <span>{group.group_name}</span>
            <span>{group.categories.length}</span>
          </GroupButton>
        ))}
      </GroupRail>

      <CategoryBody>
        <ActiveGroupHeader>
          <div>
            <ActiveGroupTitle>{activeGroup.group_name}</ActiveGroupTitle>
            <ActiveGroupMeta>
              {activeGroup.categories.length} categories in this read-only group
            </ActiveGroupMeta>
          </div>
          <SortControls aria-label="Category sort order">
            <SortButton
              type="button"
              $active={categorySort === 'alpha'}
              onClick={() => onCategorySortChange('alpha')}
            >
              A-Z
            </SortButton>
            <SortButton
              type="button"
              $active={categorySort === 'created_desc'}
              onClick={() => onCategorySortChange('created_desc')}
            >
              Newest
            </SortButton>
            <SortButton
              type="button"
              $active={categorySort === 'created_asc'}
              onClick={() => onCategorySortChange('created_asc')}
            >
              Oldest
            </SortButton>
          </SortControls>
        </ActiveGroupHeader>

        <CreateBar onSubmit={onCreate}>
          <Input
            value={draftName}
            placeholder={`New category in ${activeGroup.group_name}`}
            onChange={(event) => onDraftNameChange(event.target.value)}
            aria-label={`New category name for ${activeGroup.group_name}`}
          />
          <CheckboxLabel>
            <Checkbox
              type="checkbox"
              checked={draftTransfer}
              onChange={(event) => onDraftTransferChange(event.target.checked)}
            />
            transfer
          </CheckboxLabel>
          <Button type="submit" $primary disabled={busyKey === 'category:create' || !draftName.trim()}>
            Add category
          </Button>
        </CreateBar>

        <CategoryList>
          {activeGroup.categories.length === 0 ? (
            <Empty>No categories in this group yet.</Empty>
          ) : (
            sortedCategories.map((category) => (
              <CategoryEditorRow
                key={`${category.category_id}-${category.category_name}`}
                category={{ ...category, group_id: activeGroup.group_id }}
                groups={groups}
                isBusy={busyKey === `category:${category.category_id}`}
                onRename={onRename}
                onMove={onMove}
                onTransferChange={onTransferChange}
                onDelete={onDelete}
              />
            ))
          )}
        </CategoryList>
      </CategoryBody>
    </CategoryEditorLayout>
  );
}

export function SettingsPage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { privacyModeEnabled, togglePrivacyMode } = usePrivacyMode();
  const [busyKey, setBusyKey] = useState('');
  const [selectedModule, setSelectedModule] = useState('privacy');
  const [activeGroupId, setActiveGroupId] = useState(null);
  const [categorySort, setCategorySort] = useState('alpha');
  const [newCategoryName, setNewCategoryName] = useState('');
  const [newCategoryTransfer, setNewCategoryTransfer] = useState(false);

  const aliasesQuery = useQuery({
    queryKey: ['transaction-description-aliases'],
    queryFn: ({ signal }) => listTransactionDescriptionAliases({ signal }),
    staleTime: 30_000,
  });

  const taxonomyQuery = useQuery({
    queryKey: ['taxonomy', 'groups'],
    queryFn: ({ signal }) => listTaxonomyGroups({ signal }),
    staleTime: 30_000,
  });

  const aliases = aliasesQuery.data || [];
  const aliasesCompact = aliases.length === 0 || aliasesQuery.isError;
  const taxonomyGroups = taxonomyQuery.data || [];
  const taxonomyCategoryCount = useMemo(
    () => taxonomyGroups.reduce((total, group) => total + group.categories.length, 0),
    [taxonomyGroups],
  );
  const resolvedActiveGroup = useMemo(
    () =>
      taxonomyGroups.find((group) => group.group_id === activeGroupId) || taxonomyGroups[0] || null,
    [activeGroupId, taxonomyGroups],
  );
  const resolvedActiveGroupId = resolvedActiveGroup?.group_id || null;

  const refreshTaxonomy = async () => {
    await queryClient.invalidateQueries({ queryKey: ['taxonomy', 'groups'], refetchType: 'all' });
    await queryClient.invalidateQueries({ queryKey: ['transactions', 'list'], refetchType: 'all' });
    await queryClient.invalidateQueries({ queryKey: ['transactions', 'count'], refetchType: 'all' });
  };

  const saveAlias = async (originalDescription, customDescription) => {
    setBusyKey(originalDescription);
    try {
      await upsertTransactionDescriptionAlias(originalDescription, customDescription);
      await queryClient.invalidateQueries({ queryKey: ['transaction-description-aliases'] });
      await queryClient.invalidateQueries({ queryKey: ['transactions', 'list'] });
      toast.success('Alias saved');
    } catch (error) {
      toast.error(error.message || 'Failed to save alias');
    } finally {
      setBusyKey('');
    }
  };

  const clearAlias = async (originalDescription) => {
    setBusyKey(originalDescription);
    try {
      await deleteTransactionDescriptionAlias(originalDescription);
      await queryClient.invalidateQueries({ queryKey: ['transaction-description-aliases'] });
      await queryClient.invalidateQueries({ queryKey: ['transactions', 'list'] });
      toast.success('Alias cleared');
    } catch (error) {
      toast.error(error.message || 'Failed to clear alias');
    } finally {
      setBusyKey('');
    }
  };

  const createCategory = async (event) => {
    event.preventDefault();
    const name = newCategoryName.trim();
    if (!resolvedActiveGroup || !name) {
      return;
    }

    setBusyKey('category:create');
    try {
      const result = await createTaxonomyCategory(resolvedActiveGroup.group_id, {
        name,
        is_transfer: newCategoryTransfer,
      });
      await refreshTaxonomy();
      setNewCategoryName('');
      setNewCategoryTransfer(false);
      toast.success(result?.message || 'Category created');
    } catch (error) {
      toast.error(error.message || 'Failed to create category');
    } finally {
      setBusyKey('');
    }
  };

  const renameCategory = async (categoryId, name) => {
    setBusyKey(`category:${categoryId}`);
    try {
      const result = await renameTaxonomyCategory(categoryId, name);
      await refreshTaxonomy();
      toast.success(result?.message || 'Category renamed');
      return true;
    } catch (error) {
      toast.error(error.message || 'Failed to rename category');
      return false;
    } finally {
      setBusyKey('');
    }
  };

  const moveCategory = async (categoryId, groupId) => {
    setBusyKey(`category:${categoryId}`);
    try {
      const result = await moveTaxonomyCategory(categoryId, groupId);
      await refreshTaxonomy();
      toast.success(result?.message || 'Category moved');
    } catch (error) {
      toast.error(error.message || 'Failed to move category');
    } finally {
      setBusyKey('');
    }
  };

  const setCategoryTransfer = async (categoryId, isTransfer) => {
    setBusyKey(`category:${categoryId}`);
    try {
      const result = await setTaxonomyCategoryTransferFlag(categoryId, isTransfer);
      await refreshTaxonomy();
      toast.success(result?.message || 'Category updated');
    } catch (error) {
      toast.error(error.message || 'Failed to update category');
    } finally {
      setBusyKey('');
    }
  };

  const removeCategory = async (categoryId) => {
    setBusyKey(`category:${categoryId}`);
    try {
      const result = await deleteTaxonomyCategory(categoryId);
      await refreshTaxonomy();
      toast.success(result?.message || 'Category deleted');
    } catch (error) {
      toast.error(error.message || 'Failed to delete category');
    } finally {
      setBusyKey('');
    }
  };

  return (
    <Page>
      <Header>
        <HeaderCopy>
          <Title>Settings</Title>
          <Description>
            Manage local display preferences and transaction naming rules without changing ledger
            history.
          </Description>
        </HeaderCopy>
        <HeaderStats>
          <StatPill>{aliases.length} aliases</StatPill>
          <StatPill>Privacy {privacyModeEnabled ? 'on' : 'off'}</StatPill>
        </HeaderStats>
      </Header>

      <Workspace>
        <ModuleRail aria-label="Settings modules">
          <RailHeader>
            <RailTitle>Modules</RailTitle>
          </RailHeader>
          <ModuleList>
            <ModuleButton
              type="button"
              $active={selectedModule === 'privacy'}
              aria-pressed={selectedModule === 'privacy'}
              onClick={() => setSelectedModule('privacy')}
            >
              <ModuleButtonTitle>Display and Privacy</ModuleButtonTitle>
              <ModuleButtonMeta>Visibility preferences for the local app.</ModuleButtonMeta>
            </ModuleButton>
            <ModuleButton
              type="button"
              $active={selectedModule === 'aliases'}
              aria-pressed={selectedModule === 'aliases'}
              onClick={() => setSelectedModule('aliases')}
            >
              <ModuleButtonTitle>Description Aliases</ModuleButtonTitle>
              <ModuleButtonMeta>{aliases.length} custom transaction names.</ModuleButtonMeta>
            </ModuleButton>
            <ModuleButton
              type="button"
              $active={selectedModule === 'categories'}
              aria-pressed={selectedModule === 'categories'}
              onClick={() => setSelectedModule('categories')}
            >
              <ModuleButtonTitle>Category Editor</ModuleButtonTitle>
              <ModuleButtonMeta>
                {taxonomyGroups.length} groups, {taxonomyCategoryCount} categories.
              </ModuleButtonMeta>
            </ModuleButton>
            <ModuleButton
              type="button"
              $active={selectedModule === 'next'}
              aria-pressed={selectedModule === 'next'}
              onClick={() => setSelectedModule('next')}
            >
              <ModuleButtonTitle>Next module</ModuleButtonTitle>
              <ModuleButtonMeta>Reserved for the upcoming settings section.</ModuleButtonMeta>
            </ModuleButton>
          </ModuleList>
        </ModuleRail>

        <Content
          $fill={
            (selectedModule === 'aliases' && !aliasesCompact) ||
            (selectedModule === 'categories' && taxonomyGroups.length > 0 && !taxonomyQuery.isError)
          }
        >
          {selectedModule === 'privacy' ? (
            <PreferencePanel>
              <div>
                <PreferenceTitle>Privacy mode</PreferenceTitle>
                <PreferenceCopy>
                  Render private tagged transactions more vaguely without changing saved transaction
                  data.
                </PreferenceCopy>
              </div>
              <ToggleButton
                type="button"
                $active={privacyModeEnabled}
                aria-pressed={privacyModeEnabled}
                onClick={togglePrivacyMode}
              >
                {privacyModeEnabled ? 'Enabled' : 'Disabled'}
              </ToggleButton>
            </PreferencePanel>
          ) : null}

          {selectedModule === 'aliases' ? (
            <Panel $compact={aliasesCompact}>
              <PanelHeader>
                <PanelTitleGroup>
                  <PanelTitle>Description aliases</PanelTitle>
                  <PanelDescription>
                    Replace repetitive raw bank descriptions with readable names throughout the
                    transaction views.
                  </PanelDescription>
                </PanelTitleGroup>
                <PanelBadge>{aliasesQuery.isFetching ? 'Syncing' : `${aliases.length} saved`}</PanelBadge>
              </PanelHeader>
              <TableHeader>
                <span>Original ledger description</span>
                <span>Custom name</span>
                <span>Rows</span>
                <span>Actions</span>
              </TableHeader>
              <RowList>
                {aliasesQuery.isError ? (
                  <Empty>{aliasesQuery.error?.message || 'Unable to load aliases.'}</Empty>
                ) : aliases.length === 0 ? (
                  <Empty>{aliasesQuery.isLoading ? 'Loading aliases...' : 'No aliases yet.'}</Empty>
                ) : (
                  aliases.map((alias) => (
                    <AliasEditorRow
                      key={`${alias.id}-${alias.updated_at}`}
                      alias={alias}
                      isBusy={busyKey === alias.original_description}
                      onSave={saveAlias}
                      onDelete={clearAlias}
                    />
                  ))
                )}
              </RowList>
            </Panel>
          ) : null}

          {selectedModule === 'categories' ? (
            <Panel $compact={taxonomyGroups.length === 0 || taxonomyQuery.isError}>
              <PanelHeader>
                <PanelTitleGroup>
                  <PanelTitle>Category editor</PanelTitle>
                  <PanelDescription>
                    Create, rename, move, flag, and delete categories inside the established
                    read-only groups.
                  </PanelDescription>
                </PanelTitleGroup>
                <PanelBadge>
                  {taxonomyQuery.isFetching
                    ? 'Syncing'
                    : `${taxonomyGroups.length} groups / ${taxonomyCategoryCount} categories`}
                </PanelBadge>
              </PanelHeader>
              <CategorySettingsModule
                groups={taxonomyGroups}
                activeGroup={resolvedActiveGroup}
                activeGroupId={resolvedActiveGroupId}
                categorySort={categorySort}
                busyKey={busyKey}
                draftName={newCategoryName}
                draftTransfer={newCategoryTransfer}
                taxonomyQuery={taxonomyQuery}
                onSelectGroup={setActiveGroupId}
                onCategorySortChange={setCategorySort}
                onDraftNameChange={setNewCategoryName}
                onDraftTransferChange={setNewCategoryTransfer}
                onCreate={createCategory}
                onRename={renameCategory}
                onMove={moveCategory}
                onTransferChange={setCategoryTransfer}
                onDelete={removeCategory}
              />
            </Panel>
          ) : null}

          {selectedModule === 'next' ? (
            <ComingSoon>
              <ComingSoonTitle>Ready for the next settings module</ComingSoonTitle>
              <ComingSoonCopy>
                This slot is reserved for the upcoming settings section without crowding privacy
                controls or the alias editor.
              </ComingSoonCopy>
            </ComingSoon>
          ) : null}
        </Content>
      </Workspace>
    </Page>
  );
}
