import {
  AfterViewInit,
  Component,
  ElementRef,
  input,
  OnDestroy,
  OnInit,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Icon } from '../../../shared/icon/icon';
import { DnsList, ListType } from '../lists/admin-lists.model';
import { GroupDraft, GroupRow, emptyWhitelist } from './admin-groups.model';

export type GroupDialogState =
  { kind: 'create'; item: null } | { kind: 'edit' | 'delete' | 'promote'; item: GroupRow };

@Component({
  selector: 'app-group-dialog',
  imports: [FormsModule, Icon],
  templateUrl: './group-dialog.html',
  styleUrls: ['../lists/list-dialog.css', './group-dialog.css'],
})
export class GroupDialog implements OnInit, AfterViewInit, OnDestroy {
  readonly state = input.required<GroupDialogState>();
  readonly groups = input.required<readonly GroupRow[]>();
  readonly catalog = input.required<readonly DnsList[]>();
  readonly busy = input.required<boolean>();
  readonly saved = output<GroupDraft>();
  readonly confirmed = output<void>();
  readonly dismissed = output<void>();
  private readonly modal = viewChild.required<ElementRef<HTMLDialogElement>>('modal');
  protected name = '';
  protected mode: ListType = 'blacklist';
  protected readonly selected = new Set<number>();
  protected readonly nameError = signal('');
  protected readonly emptyWhitelist = emptyWhitelist;

  ngOnInit() {
    const group = this.state().item;
    if (group) {
      this.name = group.name;
      this.mode = group.mode;
      for (const list of group.lists) this.selected.add(list.id);
    }
  }

  ngAfterViewInit() {
    this.modal().nativeElement.showModal();
  }
  ngOnDestroy() {
    this.modal().nativeElement.close();
  }

  protected cancel() {
    if (!this.busy()) this.dismissed.emit();
  }

  protected get candidates() {
    return this.catalog().filter((list) => list.list_type === this.mode);
  }

  protected get draft(): GroupDraft {
    return {
      name: this.name.trim(),
      mode: this.mode,
      lists: this.candidates.filter((list) => this.selected.has(list.id)),
    };
  }

  protected toggle(id: number, checked: boolean) {
    if (checked) this.selected.add(id);
    else this.selected.delete(id);
  }

  protected submit() {
    if (this.busy()) return;
    const group = this.state().item;
    const draft = this.draft;
    if (!draft.name || /[\u0000-\u001f\u007f]/.test(draft.name)) {
      this.nameError.set('Saisissez un nom de groupe valide.');
    } else if (this.groups().some((g) => g.id !== group?.id && g.name === draft.name)) {
      this.nameError.set('Ce nom de groupe est déjà utilisé.');
    } else {
      if (
        !['blacklist', 'whitelist'].includes(draft.mode) ||
        (group?.lists.length && group.mode !== draft.mode) ||
        (group?.is_default && emptyWhitelist(draft))
      )
        return;
      if (
        group &&
        group.name === draft.name &&
        group.mode === draft.mode &&
        group.lists.length === draft.lists.length &&
        group.lists.every((l) => this.selected.has(l.id))
      )
        this.cancel();
      else this.saved.emit(draft);
      return;
    }
    this.modal().nativeElement.querySelector<HTMLInputElement>('#group-name')?.focus();
  }
}
