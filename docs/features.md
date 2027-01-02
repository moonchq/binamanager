# Карта обработчиков

Внутренняя документация. Статический перечень декораторов и прямых вызовов. Условия в middleware, транзитивные вызовы и покрытие тестами проверяйте отдельно. См. [архитектуру](architecture.md), [переходы](navigation.md) и [сценарии](testing.md).

## [bot/handlers/__init__.py](../bot/handlers/__init__.py)


## [bot/handlers/admin_menu.py](../bot/handlers/admin_menu.py)

- [`open_admin_menu`](../bot/handlers/admin_menu.py#L40) `router.message(Command('settings'))` `router.message(F.text.func(_a_filter))`
  → `_from_group`, `_from_private`
- [`_from_group`](../bot/handlers/admin_menu.py#L51)
  → `app.gw.send_ephemeral`, `app.repo.get_group`, `app.tidy.transient`, `can_configure`, `kb.open_group_panel`, `texts.A_OPEN_PANEL`
- [`_from_private`](../bot/handlers/admin_menu.py#L72)
  → `app.gw.send_message`, `app.tidy.anchor`, `kb.connect_group`, `kb.groups`, `texts.choose_group`

## [bot/handlers/captcha.py](../bot/handlers/captcha.py)

- [`captcha_answer`](../bot/handlers/captcha.py#L19) `router.callback_query(F.data.startswith('cap:'))`
  → `app.captcha.answer`, `app.captcha.issue`, `app.guard.captcha_solved`, `app.gw.edit_message`, `app.repo.get_flood_state`, `app.repo.get_group`

## [bot/handlers/chat_management.py](../bot/handlers/chat_management.py)

- [`manage_chat`](../bot/handlers/chat_management.py#L30)
  → `_pin`, `_preview`, `app.gw.send_ephemeral`, `app.gw.send_message`, `app.ranks.allowed`, `app.repo.get_group`, `app.repo.update_group`, `kb.start_link`, `owns_group`
- [`_pin`](../bot/handlers/chat_management.py#L69)
  → `app.gw.send_message`
- [`_preview`](../bot/handlers/chat_management.py#L96)
  → `_bot_allowed`, `app.cleanup_plans.set`, `app.gw.list_admins`, `app.gw.send_ephemeral`, `app.repo.cleanup_candidates`, `app.repo.list_ranks`, `app.repo.now`, `app.repo.trusted_ids`, `kb._btn`, `kb._kb`
- [`confirm_cleanup`](../bot/handlers/chat_management.py#L157) `router.callback_query(F.data.regexp('^cleanup:[A-Za-z0-9_-]{12}:(yes|no)$'))`
  → `_bot_allowed`, `_journal`, `app.cleanup_plans.get`, `app.cleanup_plans.pop`, `app.confirmations.get`, `app.confirmations.pop`, `app.confirmations.set`, `app.gw.edit_message`, `app.gw.send_ephemeral`, `app.perms.member`, `app.ranks.required`, `app.repo.cleanup_candidates`, `app.repo.forget_member`, `app.repo.get_group`, `app.repo.get_rank`, `app.repo.now`, `app.repo.trusted_ids`, `callback.answer`, `callback.data.split`, `callback.message.model_copy`, `owns_group`

## [bot/handlers/commands.py](../bot/handlers/commands.py)

- [`normalize`](../bot/handlers/commands.py#L33)
  → `_welcome`, `app.gw.send_message`, `app.repo.get_group`, `is_panel_owner`, `owns_group`
- [`show_id`](../bot/handlers/commands.py#L168) `router.message(Command('id'))`
  → `app.gw.send_message`
- [`shortcut`](../bot/handlers/commands.py#L176) `router.message(F.chat.type.in_({'group', 'supergroup'}), Command('info', 'trustlist', 'stopall', *PANELS))`
  → `app.gw.send_ephemeral`, `app.member_actions.set`, `app.mentions.initiator`, `app.mentions.stop`, `app.ranks.allowed`, `app.ranks.of`, `app.ranks.required`, `app.repo.active_warns`, `app.repo.get_group`, `app.repo.now`, `app.repo.trusted_ids`, `can_act_on`, `can_configure`, `kb._btn`, `kb._kb`, `owns_group`
- [`check_subscription`](../bot/handlers/commands.py#L228) `router.callback_query(F.data == 'sub:check')`
  → `app.gw.get_member`, `app.repo.get_group`, `app.repo.list_resources`, `app.subs.invalidate`, `owns_group`
- [`member_action`](../bot/handlers/commands.py#L259) `router.callback_query(F.data.startswith('member:'))`
  → `app.gw.edit_message`, `app.gw.send_ephemeral`, `app.member_actions.get`, `app.member_actions.pop`, `app.member_actions.set`, `app.ranks.of`, `app.ranks.required`, `app.repo.get_group`, `can_act_on`, `kb._btn`, `kb._kb`, `owns_group`

## [bot/handlers/common.py](../bot/handlers/common.py)

- [`render_status`](../bot/handlers/common.py#L18)
  → `app.perms.bot_rights`, `app.repo.group_counts`, `app.repo.list_resources`, `app.repo.now`, `texts.status`
- [`admin_groups`](../bot/handlers/common.py#L28)
  → `app.perms.member`, `app.ranks.resolve`, `app.repo.groups_with_rank`, `is_main_bot`
- [`connect_group`](../bot/handlers/common.py#L52)
  → `app.ranks.of`, `app.repo.add_bot_group`, `app.repo.get_group`, `app.repo.get_personal_bot_by_telegram_id`, `app.repo.register_group`, `app.repo.set_rank`, `owns_group`
- [`is_group_owner`](../bot/handlers/common.py#L75)
  → `app.ranks.of`
- [`owner_mention`](../bot/handlers/common.py#L80)
  → `app.gw.list_admins`
- [`ask_owner_to_connect`](../bot/handlers/common.py#L88)
  → `app.gw.send_message`, `texts.group_added`
- [`group_invite`](../bot/handlers/common.py#L95)
  → `app.gw.create_invite`, `app.repo.update_group`
- [`can_configure`](../bot/handlers/common.py#L108)
  → `app.ranks.allowed`, `app.repo.get_group`, `owns_group`

## [bot/handlers/duel_emoji_admin.py](../bot/handlers/duel_emoji_admin.py)

- [`emoji_id`](../bot/handlers/duel_emoji_admin.py#L54) `router.message(F.chat.type == 'private', Command('emojiid'))`
  → `_PACK.fullmatch`, `_ids`, `_preview`, `app.confirmations.set`, `app.duels.icons`, `app.perms.is_owner`, `app.repo.kv_set`, `message.answer`
- [`received_emoji`](../bot/handlers/duel_emoji_admin.py#L103) `router.message(WaitingEmoji())`
  → `_ids`, `app.confirmations.pop`, `message.answer`

## [bot/handlers/duels.py](../bot/handlers/duels.py)

- [`start_duel`](../bot/handlers/duels.py#L19)
  → `app.duels.icons`, `app.gw.send_ephemeral`, `app.repo.duels.bind`, `app.repo.duels.create`, `app.repo.duels.discard_unpublished`, `app.repo.get_group`, `app.repo.luna_balance`, `owns_group`
- [`duel_action`](../bot/handlers/duels.py#L61) `router.callback_query(F.data.regexp('^duel:[a-f0-9]{24}:[0-9]{1,10}:(accept|reject|spin|shoot|rematch)$'))`
  → `app.duels.render`, `app.repo.duels.move`, `app.repo.get_group`, `callback.answer`, `callback.data.split`, `owns_group`
- [`duel_group_profile`](../bot/handlers/duels.py#L84)
  → `app.duels.icons`, `app.gw.send_ephemeral`, `app.repo.duels.stats`, `app.repo.get_group`, `owns_group`

## [bot/handlers/group.py](../bot/handlers/group.py)

- [`anonymous_admin`](../bot/handlers/group.py#L86) `router.message(Command('setup', 'status', 'help'), lambda m: m.sender_chat is not None and m.sender_chat.id == m.chat.id)`
  → `app.gw.send_message`
- [`group_setup`](../bot/handlers/group.py#L91) `router.message(Command('setup'), GroupAdmin())`
  → `app.gw.send_message`, `app.perms.bot_rights`, `app.repo.get_group`, `app.repo.has_started`, `app.repo.list_resources`, `can_configure`, `is_group_owner`, `texts.panel`, `texts.setup_done`
- [`group_status`](../bot/handlers/group.py#L111) `router.message(Command('status'), Allowed('status'))`
  → `app.gw.send_message`, `app.repo.get_group`
- [`group_help`](../bot/handlers/group.py#L122) `router.message(Command('help'))`
  → `app.gw.send_message`, `texts.help_group`
- [`group_message`](../bot/handlers/group.py#L135) `router.message()`
  → `_transcribe`, `_user_name`, `_voice_tasks.add`, `app.guard.handle`, `app.repo.get_group`, `app.repo.migrate_group`, `app.repo.note_activity`, `app.repo.note_member`, `app.repo.remember_username`, `owns_group`
- [`_transcribe`](../bot/handlers/group.py#L190)
  → `app.speech.busy`, `app.speech.fits`, `app.speech.transcribe`, `message.bot.download`, `message.bot.send_message`, `texts.voice_text`

## [bot/handlers/inline.py](../bot/handlers/inline.py)

- [`inline_help`](../bot/handlers/inline.py#L54) `router.inline_query()`
  → `_article`

## [bot/handlers/luna.py](../bot/handlers/luna.py)

`LunaInput` · custom

- [`_luna_home`](../bot/handlers/luna.py#L32)
  → `app.gw.edit_message`, `app.repo.luna_balance`, `kb.luna_menu`, `texts.luna_home`
- [`luna_callback`](../bot/handlers/luna.py#L41) `router.callback_query(F.data.startswith('luna:'))`
  → `_luna_home`, `app.confirmations.get`, `app.confirmations.pop`, `app.confirmations.set`, `app.gw.edit_message`, `app.repo.luna_history`, `app.stars.invoice`, `kb._btn`, `kb.luna_back`, `kb.luna_custom_back`, `kb.luna_packs`, `state.clear`, `state.set_state`, `texts.luna_buy`, `texts.luna_custom_prompt`, `texts.luna_history`
- [`luna_custom_amount`](../bot/handlers/luna.py#L111) `router.message(LunaInput.custom, F.chat.type == 'private', F.text)`
  → `app.confirmations.get`, `app.confirmations.pop`, `app.confirmations.set`, `app.gw.send_message`, `app.repo.luna_balance`, `app.stars.invoice`, `app.tidy.transient`, `kb.luna_menu`, `state.clear`, `texts.luna_home`
- [`pre_checkout`](../bot/handlers/luna.py#L153) `router.pre_checkout_query()`
  → `app.stars.checkout`
- [`paid`](../bot/handlers/luna.py#L169) `router.message(F.successful_payment)`
  → `app.stars.settle`

## [bot/handlers/marriages.py](../bot/handlers/marriages.py)

- [`_target`](../bot/handlers/marriages.py#L67)
  → `_member`, `_number`, `app.repo.user_by_username`
- [`_rank`](../bot/handlers/marriages.py#L114)
  → `app.perms.member`, `app.ranks.required`, `app.ranks.resolve`, `app.repo.get_rank`
- [`_offer`](../bot/handlers/marriages.py#L127)
  → `app.confirmations.get`, `app.confirmations.set`, `app.gw.send_message`, `app.marriage_offers.get`, `app.marriage_offers.set`, `app.repo.marriage_of`, `kb._btn`, `kb._kb`
- [`_answer_offer`](../bot/handlers/marriages.py#L154)
  → `_rank`, `app.marriage_offers.consume`, `app.marriage_offers.get`, `app.repo.marry`
- [`_confirm`](../bot/handlers/marriages.py#L171)
  → `app.gw.send_ephemeral`, `app.marriage_actions.set`, `kb._btn`, `kb._kb`
- [`handle_marriage`](../bot/handlers/marriages.py#L198)
  → `_age`, `_answer_offer`, `_confirm`, `_extension_units`, `_manage_pair`, `_number`, `_offer`, `_offer_detective`, `_pair`, `_rank`, `_target`, `app.gw.send_ephemeral`, `app.gw.send_message`, `app.repo.get_group`, `app.repo.marriage_list`, `app.repo.marriage_of`, `app.repo.now`, `app.repo.update_group`, `owns_group`
- [`_manage_pair`](../bot/handlers/marriages.py#L291)
  → `_confirm`, `_number`, `_pair`, `_target`, `app.repo.marriage_of`, `app.repo.marry`
- [`_divorce_left`](../bot/handlers/marriages.py#L320)
  → `app.repo.end_marriage`, `app.repo.marriage_list`
- [`answer_offer`](../bot/handlers/marriages.py#L335) `router.callback_query(F.data.regexp('^wed:[A-Za-z0-9_-]{16}:(yes|no)$'))`
  → `_answer_offer`, `app.gw.edit_message`, `app.repo.get_group`, `callback.answer`, `callback.data.split`, `owns_group`
- [`confirm_action`](../bot/handlers/marriages.py#L353) `router.callback_query(F.data.regexp('^marriage:[A-Za-z0-9_-]{16}:(yes|no)$'))`
  → `_divorce_left`, `_rank`, `app.gw.edit_message`, `app.gw.send_ephemeral`, `app.marriage_actions.consume`, `app.marriage_actions.get`, `app.repo.end_marriage`, `app.repo.extend_marriage`, `app.repo.get_group`, `app.repo.reset_marriages`, `callback.answer`, `callback.data.split`, `owns_group`
- [`_offer_detective`](../bot/handlers/marriages.py#L385)
  → `app.confirmations.get`, `app.confirmations.pop`, `app.confirmations.set`, `app.detective_orders.pop`, `app.detective_orders.set`, `app.gw.send_ephemeral`, `app.repo.marriage_of`, `kb._btn`, `kb._kb`, `kb.start_link`
- [`_detective_lines`](../bot/handlers/marriages.py#L424)
  → `_age`, `_member`, `app.repo.detective_marriages`, `app.repo.now`, `is_main_bot`
- [`confirm_detective`](../bot/handlers/marriages.py#L439) `router.callback_query(F.data.regexp('^detective:[A-Za-z0-9_-]{16}:(yes|no)$'))`
  → `_detective_lines`, `_member`, `app.detective_orders.consume`, `app.detective_orders.get`, `app.gw.edit_message`, `app.repo.finish_detective`, `app.repo.get_group`, `app.repo.luna_balance`, `app.repo.luna_debit_external`, `app.repo.marriage_of`, `callback.answer`, `callback.data.split`, `owns_group`
- [`recover_detective_payments`](../bot/handlers/marriages.py#L504)
  → `repo.refund_expired_detectives`

## [bot/handlers/members.py](../bot/handlers/members.py)

- [`on_chat_member`](../bot/handlers/members.py#L25) `router.chat_member()`
  → `_track_ban`, `app.perms.invalidate`, `app.perms.member`, `app.repo.end_marriage`, `app.repo.get_group`, `app.repo.groups_for_resource`, `app.repo.marriage_of`, `app.repo.owner.creator_changed`, `app.repo.owner.lock`, `app.subs.invalidate`, `owns_group`
- [`on_my_chat_member`](../bot/handlers/members.py#L60) `router.my_chat_member()`
  → `app.gw.migrated_to`, `app.gw.send_message`, `app.perms.invalidate`, `app.repo.add_bot_group`, `app.repo.delete_group`, `app.repo.get_group`, `app.repo.get_personal_bot_by_telegram_id`, `app.repo.migrate_group`, `app.repo.owner.track_chat`, `app.repo.remember_bot_adder`, `app.repo.remove_bot_group`, `app.repo.update_group`, `is_group_owner`, `is_main_bot`, `owns_group`, `texts.rights_alert`, `texts.setup_done`
- [`_track_ban`](../bot/handlers/members.py#L130)
  → `_muted`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.forget_member`, `app.repo.note_member`, `app.repo.remember_username`, `app.repo.remove_ban`, `app.repo.remove_mute`

## [bot/handlers/mention_all.py](../bot/handlers/mention_all.py)

`MentionInput` · template, template_name, allowed

- [`mention_all`](../bot/handlers/mention_all.py#L175) `router.message(AllFilter())`
  → `_journal`, `_name`, `_paused.get`, `_paused.pop`, `_paused.set`, `_split_template`, `_tell`, `app.mentions.initiator`, `app.mentions.summon`, `app.ranks.of`, `app.ranks.required`, `app.repo.get_group`, `app.repo.get_mention_template`, `app.repo.now`, `app.repo.set_mention_optout`, `owns_group`, `texts.all_coverage`, `texts.all_wait`, `texts.error`, `texts.mod_rank_low`
- [`_panel_auth`](../bot/handlers/mention_all.py#L293)
  → `app.repo.get_group`, `can_configure`
- [`_edit`](../bot/handlers/mention_all.py#L306)
  → `app.gw.edit_message`
- [`_main_view`](../bot/handlers/mention_all.py#L313)
  → `app.mentions.member_count`, `app.ranks.required`, `app.repo.count_group_members`, `app.repo.get_group`, `kb.mention_menu`, `require_group`, `texts.mentions_view`
- [`_templates_view`](../bot/handlers/mention_all.py#L329)
  → `app.repo.get_group`, `app.repo.list_mention_templates`, `kb.mention_templates_kb`, `require_group`, `texts.mentions_templates_view`
- [`_allowed_view`](../bot/handlers/mention_all.py#L335)
  → `app.ranks.required`, `app.repo.get_group`, `kb.mention_allowed_kb`, `require_group`, `texts.mentions_allowed_view`
- [`mention_panel_cb`](../bot/handlers/mention_all.py#L343) `router.callback_query(F.data.func(_is_mention_cb))`
  → `_allowed_view`, `_edit`, `_main_view`, `_panel_auth`, `_templates_view`, `app.repo.delete_mention_template`, `app.repo.get_group`, `app.repo.update_group`, `kb.panel_back`, `require_group`, `state.clear`, `state.set_state`, `state.update_data`
- [`_state_group`](../bot/handlers/mention_all.py#L429)
  → `app.tidy.transient`, `can_configure`, `state.clear`, `state.get_data`
- [`_resolve_user`](../bot/handlers/mention_all.py#L440)
  → `app.repo.user_by_username`
- [`_cancel_input`](../bot/handlers/mention_all.py#L457)
  → `app.tidy.transient`, `kb.menu_text`, `state.clear`
- [`_send_mention_panel`](../bot/handlers/mention_all.py#L466)
  → `_allowed_view`, `_main_view`, `_templates_view`, `app.gw.send_message`
- [`input_template`](../bot/handlers/mention_all.py#L477) `router.message(StateFilter(MentionInput.template), F.chat.type == 'private')`
  → `_cancel_input`, `_state_group`, `app.gw.send_message`, `app.tidy.transient`, `kb.panel_back`, `state.set_state`, `state.update_data`, `texts.error`
- [`input_template_name`](../bot/handlers/mention_all.py#L507) `router.message(StateFilter(MentionInput.template_name), F.chat.type == 'private')`
  → `_cancel_input`, `_send_mention_panel`, `_state_group`, `app.repo.save_mention_template`, `app.tidy.transient`, `state.clear`, `state.get_data`, `texts.al_template_saved`, `texts.error`
- [`input_allowed`](../bot/handlers/mention_all.py#L536) `router.message(StateFilter(MentionInput.allowed), F.chat.type == 'private')`
  → `_cancel_input`, `_resolve_user`, `_send_mention_panel`, `_state_group`, `app.perms.member`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `state.clear`, `texts.error`, `texts.success`

## [bot/handlers/moderation.py](../bot/handlers/moderation.py)

- [`bot_ads`](../bot/handlers/moderation.py#L54)
  → `app.ads.check`, `app.ads.record`, `app.ads.seen.get`, `app.ads.seen.set`, `app.gw.delete_message`, `app.journal.write`, `app.repo.add_ad_marks`, `app.repo.get_group`, `app.repo.is_trusted`, `app.repo.record_ad_deletion`, `kb.not_ad`, `owns_group`
- [`edited_message`](../bot/handlers/moderation.py#L118) `router.edited_message()`
  → `app.guard.check_edit`, `app.repo.get_group`, `owns_group`
- [`_tell`](../bot/handlers/moderation.py#L157)
  → `_name`, `app.gw.send_message`, `app.tidy.transient`
- [`_whisper`](../bot/handlers/moderation.py#L172)
  → `app.gw.send_ephemeral`, `app.tidy.transient`
- [`_resolve_target`](../bot/handlers/moderation.py#L197)
  → `_name`, `_real_reply`, `app.repo.user_by_username`
- [`_bot_allowed`](../bot/handlers/moderation.py#L224)
  → `app.perms.bot_rights`, `texts.mod_bot_rights`
- [`_protected`](../bot/handlers/moderation.py#L233)
  → `app.perms.member`, `app.ranks.of`, `can_act_on`, `texts.mod_target_admin`, `texts.mod_target_bot`, `texts.mod_target_higher`
- [`_journal`](../bot/handlers/moderation.py#L245)
  → `_name`, `app.journal.write`, `texts.log_entry`
- [`moderation`](../bot/handlers/moderation.py#L261) `router.message(ModCommandFilter())`
  → `_add_back`, `_amnesty_ask`, `_delete`, `_info`, `_list_page`, `_report`, `_resolve_target`, `_set_rank`, `_tell`, `app.gw.send_message`, `app.ranks.of`, `app.ranks.required`, `app.repo.get_group`, `app.tidy.transient`, `is_developer`, `owns_group`, `texts.cmd_hint`, `texts.mod_rank_low`
- [`apply_action`](../bot/handlers/moderation.py#L360)
  → `_bot_allowed`, `_journal`, `_known_name`, `_protected`, `_tell`, `_unwarn`, `_warn`, `app.flood.reset`, `app.gw.ban`, `app.gw.restrict`, `app.gw.send_message`, `app.gw.unban`, `app.gw.unrestrict`, `app.ranks.required`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.add_punishment`, `app.repo.add_trusted`, `app.repo.now`, `app.repo.remove_ban`, `app.repo.remove_mute`, `app.repo.remove_trusted`, `app.repo.set_flood_state`, `texts.mod_done`
- [`_delete`](../bot/handlers/moderation.py#L446)
  → `_bot_allowed`, `_journal`, `_name`, `_real_reply`, `_tell`, `app.gw.delete_message`
- [`_warn_settings`](../bot/handlers/moderation.py#L465)
  → `app.repo.get_group`
- [`_warn`](../bot/handlers/moderation.py#L472)
  → `_journal`, `_known_name`, `_tell`, `_warn_settings`, `app.gw.ban`, `app.gw.restrict`, `app.gw.send_message`, `app.repo.active_warns`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.add_punishment`, `app.repo.add_warn`, `app.repo.clear_warns`, `app.repo.now`, `texts.punishment_label`, `texts.warn_done`, `texts.warn_limit_hit`
- [`_unwarn`](../bot/handlers/moderation.py#L530)
  → `_journal`, `_tell`, `_warn_settings`, `app.gw.send_message`, `app.repo.active_warns`, `app.repo.now`, `app.repo.remove_last_warn`, `texts.unwarn_done`
- [`_set_rank`](../bot/handlers/moderation.py#L550)
  → `_assignable`, `_journal`, `_tell`, `app.gw.send_message`, `app.ranks.of`, `app.repo.set_rank`, `can_act_on`, `can_assign`, `texts.mod_cant_assign`, `texts.mod_done`, `texts.mod_target_bot`, `texts.mod_target_higher`
- [`_info`](../bot/handlers/moderation.py#L612)
  → `_name`, `_resolve_target`, `_tell`, `_warn_settings`, `app.ranks.of`, `app.ranks.staff`, `app.repo.active_warns`, `app.repo.now`, `texts.rank_info`, `texts.staff_list`, `texts.warns_list`
- [`_list_page`](../bot/handlers/moderation.py#L644)
  → `_warn_settings`, `app.repo.active_bans`, `app.repo.active_mutes`, `app.repo.now`, `app.repo.warned_members`, `kb._btn`, `kb._kb`
- [`list_page`](../bot/handlers/moderation.py#L675) `router.callback_query(F.data.regexp('^lst:[0-9]{1,19}:(banlist|mutelist|warnlist):[0-9]{1,8}$'))`
  → `_list_page`, `app.gw.edit_message`, `app.ranks.allowed`, `app.repo.get_group`, `owns_group`
- [`_add_back`](../bot/handlers/moderation.py#L700)
  → `_journal`, `_name`, `_tell`, `app.gw.create_invite`, `app.gw.send_ephemeral`, `app.gw.send_message`, `app.gw.unban`, `app.perms.bot_rights`, `app.perms.member`, `app.ranks.required`, `app.repo.has_started`, `app.repo.now`, `app.repo.remove_ban`, `app.tidy.transient`, `kb.join_link`, `texts.add_done`, `texts.add_invite_dm`, `texts.add_link_for_admin`, `texts.invite_return`, `texts.mod_bot_rights`, `texts.mod_target_bot`
- [`_amnesty_ask`](../bot/handlers/moderation.py#L756)
  → `_name`, `_tell`, `app.confirmations.set`, `app.repo.active_bans`, `app.tidy.transient`, `kb.amnesty_confirm`, `texts.amnesty_ask`
- [`amnesty_button`](../bot/handlers/moderation.py#L772) `router.callback_query(F.data.startswith('am:'))`
  → `_amnesty_running.add`, `_amnesty_running.discard`, `_name`, `app.confirmations.consume`, `app.gw.delete_message`, `app.gw.send_message`, `app.gw.unban`, `app.journal.write`, `app.ranks.of`, `app.ranks.required`, `app.repo.active_bans`, `app.repo.get_group`, `app.repo.remove_ban`, `owns_group`, `texts.amnesty_done`, `texts.log_entry`, `texts.mod_rank_low`
- [`_report`](../bot/handlers/moderation.py#L837)
  → `_journal`, `_name`, `_real_reply`, `_whisper`, `app.gw.delete_message`, `app.gw.send_message`, `app.ranks.staff`, `app.repo.has_started`, `app.reports.add`, `app.reports.allow`, `app.reports.get`, `kb.report_actions`, `texts.report_dm`, `texts.report_sent`

## [bot/handlers/multibots.py](../bot/handlers/multibots.py)

`BotFlow` · token, confirm, search, retoken, retoken_confirm

- [`_redirect`](../bot/handlers/multibots.py#L53)
  → `_main_link`, `app.gw.send_message`, `state.clear`
- [`_authorized`](../bot/handlers/multibots.py#L62)
  → `_edit`, `_main_link`, `_private`, `is_main_bot`
- [`_edit`](../bot/handlers/multibots.py#L78)
  → `app.gw.edit_message`
- [`_owned_bot`](../bot/handlers/multibots.py#L92)
  → `_int_part`, `app.repo.get_personal_bot`
- [`_bots_page`](../bot/handlers/multibots.py#L104)
  → `app.repo.count_bot_groups`, `app.repo.list_personal_bots`
- [`_home_data`](../bot/handlers/multibots.py#L125)
  → `_bots_page`, `app.repo.luna_balance`, `kb.bots_list_kb`, `texts.my_bots`
- [`_render_home`](../bot/handlers/multibots.py#L133)
  → `_edit`, `_home_data`, `state.get_data`
- [`open_my_bots`](../bot/handlers/multibots.py#L148) `router.message(F.chat.type == 'private', Command('multibot'))` `router.message(F.chat.type == 'private', F.text.func(lambda text: isinstance(text, str) and text.strip().lower() == kb.BTN_MULTIBOT.lower()))`
  → `_home_data`, `_redirect`, `app.gw.send_message`, `is_main_bot`, `kb.BTN_MULTIBOT.lower`, `state.clear`
- [`mb_home`](../bot/handlers/multibots.py#L160) `router.callback_query(F.data.in_({'mb:home', 'mb:list'}))`
  → `_authorized`, `_render_home`, `state.clear`
- [`mb_list`](../bot/handlers/multibots.py#L169) `router.callback_query(F.data.startswith('mb:list:'))`
  → `_authorized`, `_int_part`, `_render_home`
- [`mb_search`](../bot/handlers/multibots.py#L181) `router.callback_query(F.data == 'mb:search')`
  → `_authorized`, `_edit`, `kb.bot_cancel_kb`, `state.clear`, `state.set_state`
- [`mb_search_input`](../bot/handlers/multibots.py#L191) `router.message(StateFilter(BotFlow.search), F.chat.type == 'private')`
  → `_TOKENISH.search`, `_home_data`, `_redirect`, `app.gw.delete_message`, `app.gw.send_message`, `app.tidy.transient`, `is_main_bot`, `state.clear`, `state.update_data`
- [`mb_new`](../bot/handlers/multibots.py#L222) `router.callback_query(F.data == 'mb:new')`
  → `_authorized`, `_edit`, `app.repo.luna_balance`, `kb.bot_new_kb`, `state.clear`, `texts.bot_create_instruction`
- [`_show_plans`](../bot/handlers/multibots.py#L246)
  → `_edit`, `_plan_menu`, `app.repo.luna_balance`
- [`mb_add`](../bot/handlers/multibots.py#L260) `router.callback_query(F.data == 'mb:add')`
  → `_authorized`, `_show_plans`, `state.clear`
- [`mb_plan`](../bot/handlers/multibots.py#L269) `router.callback_query(F.data.regexp('^mb:plan:[a-z0-9]+$'))`
  → `_authorized`, `_edit`, `app.repo.luna_balance`, `kb.bot_cancel_kb`, `state.clear`, `state.set_data`, `state.set_state`, `texts.bot_token_wait`, `texts.mb_need_balance`
- [`mb_token`](../bot/handlers/multibots.py#L288) `router.message(StateFilter(BotFlow.token), F.chat.type == 'private')`
  → `_home_data`, `_redirect`, `app.cipher.encrypt`, `app.cipher.fingerprint`, `app.gw.delete_message`, `app.gw.send_message`, `app.repo.get_personal_bot_by_telegram_id`, `app.repo.get_personal_bot_by_token_hash`, `app.repo.luna_balance`, `app.tidy.junk`, `app.tidy.transient`, `is_main_bot`, `is_main_bot_token`, `kb.bot_cancel_kb`, `kb.bot_confirm_kb`, `state.clear`, `state.get_data`, `state.set_state`, `state.update_data`, `texts.bot_confirm`, `texts.bot_token_checking`, `texts.bot_token_invalid`
- [`mb_create`](../bot/handlers/multibots.py#L369) `router.callback_query(F.data.regexp('^mb:create(:|$)'))`
  → `_authorized`, `_edit`, `_render_home`, `app.cipher.decrypt`, `app.repo.luna_balance`, `kb.bot_cancel_kb`, `kb.bot_created_kb`, `state.clear`, `state.get_data`, `state.get_state`, `texts.bot_create_error`, `texts.bot_created`
- [`mb_cancel`](../bot/handlers/multibots.py#L410) `router.callback_query(F.data == 'mb:cancel')`
  → `_authorized`, `_render_home`, `state.clear`
- [`mb_bot`](../bot/handlers/multibots.py#L419) `router.callback_query(F.data.startswith('mb:b:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.count_bot_groups`, `app.repo.now`, `kb.bot_panel_kb`, `state.clear`, `texts.bot_panel`
- [`mb_settings`](../bot/handlers/multibots.py#L432) `router.callback_query(F.data.startswith('mb:set:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `kb.bot_settings_kb`, `state.clear`, `texts.bot_settings_view`
- [`mb_toggle`](../bot/handlers/multibots.py#L444) `router.callback_query(F.data.startswith('mb:t:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `app.repo.now`, `kb.bot_panel_kb`, `kb.bot_settings_kb`, `texts.bot_panel`, `texts.bot_settings_view`
- [`mb_retoken`](../bot/handlers/multibots.py#L469) `router.callback_query(F.data.startswith('mb:rt:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `kb.bot_cancel_kb`, `state.clear`, `state.set_state`, `state.update_data`, `texts.bot_retoken_wait`
- [`mb_retoken_token`](../bot/handlers/multibots.py#L483) `router.message(StateFilter(BotFlow.retoken), F.chat.type == 'private')`
  → `_redirect`, `app.cipher.encrypt`, `app.cipher.fingerprint`, `app.gw.delete_message`, `app.gw.send_message`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `app.repo.get_personal_bot_by_telegram_id`, `app.repo.get_personal_bot_by_token_hash`, `app.repo.now`, `app.tidy.junk`, `app.tidy.transient`, `is_main_bot`, `is_main_bot_token`, `kb.bot_cancel_kb`, `kb.bot_panel_kb`, `kb.bot_retoken_confirm_kb`, `state.clear`, `state.get_data`, `state.set_state`, `state.update_data`, `texts.bot_panel`, `texts.bot_retoken_confirm`, `texts.bot_token_checking`, `texts.bot_token_invalid`
- [`mb_retoken_confirm`](../bot/handlers/multibots.py#L576) `router.callback_query(F.data.startswith('mb:rtc:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `_render_home`, `app.cipher.decrypt`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `app.repo.now`, `kb.bot_panel_kb`, `kb.bot_settings_kb`, `state.clear`, `state.get_data`, `state.get_state`, `texts.bot_panel`, `texts.bot_settings_view`, `texts.error`
- [`mb_profile`](../bot/handlers/multibots.py#L613) `router.callback_query(F.data.startswith('mb:prof:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.multibots.get_profile`, `kb.bot_profile_kb`, `texts.bot_profile_view`
- [`mb_profile_apply`](../bot/handlers/multibots.py#L625) `router.callback_query(F.data.startswith('mb:profapply:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.multibots.apply_profile`, `app.multibots.get_profile`, `kb.bot_profile_kb`, `texts.MB_DEFAULT_DESCRIPTION.format`, `texts.MB_SHORT_DESCRIPTION.format`, `texts.bot_profile_view`
- [`mb_groups`](../bot/handlers/multibots.py#L643) `router.callback_query(F.data.regexp('^mb:groups:[0-9]{1,10}:[0-9]{1,8}$'))`
  → `_authorized`, `_edit`, `_int_part`, `_owned_bot`, `app.repo.count_bot_groups`, `app.repo.list_bot_groups`, `kb.bot_groups_kb`, `texts.bot_groups_view`
- [`mb_stats`](../bot/handlers/multibots.py#L655) `router.callback_query(F.data.startswith('mb:stat:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.count_bot_errors`, `app.repo.count_bot_groups`, `kb.bot_stats_kb`, `texts.bot_stats_view`
- [`mb_errors`](../bot/handlers/multibots.py#L668) `router.callback_query(F.data.startswith('mb:err:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.list_bot_errors`, `kb.bot_errors_kb`, `texts.bot_errors_view`
- [`mb_delete_ask`](../bot/handlers/multibots.py#L680) `router.callback_query(F.data.startswith('mb:da:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.confirmations.set`, `kb.bot_delete_kb`, `texts.bot_delete_ask`
- [`mb_delete`](../bot/handlers/multibots.py#L693) `router.callback_query(F.data.startswith('mb:d:'))`
  → `_authorized`, `_edit`, `_home_data`, `_owned_bot`, `app.confirmations.consume`, `state.clear`, `texts.bot_deleted`
- [`personal_token`](../bot/handlers/multibots.py#L719) `router.message(F.chat.type == 'private', PersonalToken())`
  → `_redirect`, `app.gw.delete_message`, `app.gw.send_message`
- [`mb_renew_plans`](../bot/handlers/multibots.py#L730) `router.callback_query(F.data.regexp('^mb:plans:[0-9]{1,10}$'))`
  → `_authorized`, `_owned_bot`, `_show_plans`
- [`mb_renew_quote`](../bot/handlers/multibots.py#L741) `router.callback_query(F.data.regexp('^mb:renew:[0-9]{1,10}:[a-z0-9]+$'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.confirmations.set`, `app.repo.luna_balance`, `kb._btn`, `kb._kb`, `texts.mb_need_balance`
- [`mb_renew_pay`](../bot/handlers/multibots.py#L770) `router.callback_query(F.data.regexp('^mb:renewpay:[0-9]{1,10}:[A-Za-z0-9_-]{12}$'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.confirmations.consume`, `app.confirmations.get`, `app.multibots.refresh_subscription`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `app.repo.now`, `app.repo.renew_personal_bot`, `kb.bot_panel_kb`, `texts.bot_panel`

## [bot/handlers/owner_ops.py](../bot/handlers/owner_ops.py)

`OwnerInput` · query, luna, luna_amount, luna_term, luna_days, broadcast, options

- [`open_panel`](../bot/handlers/owner_ops.py#L68) `router.message(Command('a'))`
  → `_home`, `_private_owner`, `app.gw.send_message`, `app.owner_confirm.set`, `state.clear`
- [`panel_button`](../bot/handlers/owner_ops.py#L99) `router.callback_query(F.data.startswith('oa:'))`
  → `_button`, `_confirmation`, `_edit`, `_execute`, `_group`, `_home`, `_id`, `_listing`, `_luna_confirm`, `_mail_button`, `_multibot`, `_nav`, `_page`, `_request`, `_screen`, `_settings`, `_wallet`, `_wallet_buttons`, `app.owner_confirm.consume`, `app.owner_confirm.get`, `app.repo.list_all_personal_bots`, `app.repo.owner.lock`, `state.clear`, `state.get_data`, `state.get_state`, `state.set_state`, `state.update_data`
- [`_edit`](../bot/handlers/owner_ops.py#L203)
  → `app.gw.edit_message`
- [`_listing`](../bot/handlers/owner_ops.py#L208)
  → `_button`, `_edit`, `_nav`, `_screen`, `app.repo.owner.chats`, `app.repo.owner.directory`, `state.get_data`
- [`search_input`](../bot/handlers/owner_ops.py#L226) `router.message(OwnerInput.query, F.text)`
  → `_button`, `_private_owner`, `_screen`, `app.gw.send_message`, `state.get_data`, `state.set_state`, `state.update_data`
- [`_wallet`](../bot/handlers/owner_ops.py#L238)
  → `app.repo.luna_balance`, `app.repo.luna_history`, `app.repo.owner.directory`, `app.repo.owner.user_groups`
- [`luna_input`](../bot/handlers/owner_ops.py#L264) `router.message(OwnerInput.luna, F.text)`
  → `_id`, `_private_owner`, `_wallet`, `_wallet_buttons`, `app.gw.send_message`, `app.repo.owner.directory`, `message.answer`, `state.set_state`
- [`luna_amount`](../bot/handlers/owner_ops.py#L280) `router.message(OwnerInput.luna_amount, F.text)`
  → `_button`, `_id`, `_private_owner`, `_screen`, `app.gw.send_message`, `app.repo.owner.lock`, `message.answer`, `state.get_data`, `state.get_state`, `state.set_state`, `state.update_data`
- [`luna_days`](../bot/handlers/owner_ops.py#L316) `router.message(OwnerInput.luna_days, F.text)`
  → `_id`, `_luna_confirm`, `_private_owner`, `app.repo.owner.lock`, `message.answer`, `state.get_data`, `state.get_state`
- [`_luna_confirm`](../bot/handlers/owner_ops.py#L332)
  → `_confirmation`, `_edit`, `app.gw.send_message`, `state.set_state`, `state.update_data`
- [`_multibot`](../bot/handlers/owner_ops.py#L348)
  → `_button`, `_edit`, `_screen`, `app.multibots.is_running`, `app.repo.get_personal_bot`, `kb._btn`
- [`_group`](../bot/handlers/owner_ops.py#L369)
  → `_button`, `_edit`, `_screen`, `app.repo.now`, `app.repo.owner.access`, `kb._btn`
- [`_request`](../bot/handlers/owner_ops.py#L423)
  → `_button`, `_edit`, `_screen`, `app.gw.send_ephemeral`, `app.gw.send_message`, `app.repo.owner.audit`, `app.repo.owner.change_access`, `app.repo.owner.lock`, `app.repo.owner.request`, `kb._btn`, `kb._kb`
- [`creator_answer`](../bot/handlers/owner_ops.py#L459) `router.callback_query(F.data.regexp('^ga:(active|rejected|revoked):[0-9a-f]{24}$'))`
  → `_button`, `_screen`, `app.gw.edit_message`, `app.gw.send_ephemeral`, `app.gw.send_message`, `app.repo.owner.access_token`, `app.repo.owner.change_access`, `app.repo.owner.lock`, `kb._btn`, `kb._kb`
- [`access_overview`](../bot/handlers/owner_ops.py#L502) `router.message(Command('bina_access'), F.chat.type.in_(('group', 'supergroup')))`
  → `_page`, `app.gw.send_ephemeral`, `app.repo.now`, `app.repo.owner.access`, `app.repo.owner.audit_rows`, `kb._btn`, `kb._kb`
- [`delegated`](../bot/handlers/owner_ops.py#L529)
  → `app.repo.get_group`, `app.repo.owner.audit`, `app.repo.owner.lock`
- [`_execute`](../bot/handlers/owner_ops.py#L556)
  → `_id`, `_wallet`, `app.multibots.start_by_id`, `app.multibots.stop_by_id`, `app.repo.delete_group`, `app.repo.get_group`, `app.repo.get_personal_bot`, `app.repo.now`, `app.repo.owner.access`, `app.repo.owner.add_broadcast`, `app.repo.owner.audit`, `app.repo.owner.broadcast`, `app.repo.owner.broadcast_totals`, `app.repo.owner.cancel_broadcast`, `app.repo.owner.lock`, `app.repo.owner.luna`, `app.repo.owner.track_chat`, `app.repo.update_personal_bot`
- [`_mail_button`](../bot/handlers/owner_ops.py#L632)
  → `_button`, `_confirmation`, `_draft_menu`, `_edit`, `_nav`, `_page`, `_screen`, `app.gw.send_message`, `app.repo.now`, `app.repo.owner.broadcasts`, `state.clear`, `state.get_data`, `state.set_data`, `state.set_state`, `state.update_data`
- [`broadcast_source`](../bot/handlers/owner_ops.py#L740) `router.message(OwnerInput.broadcast)`
  → `_draft_menu`, `_private_owner`, `app.gw.send_message`, `app.repo.owner.lock`, `message.answer`, `state.get_data`, `state.update_data`
- [`broadcast_options`](../bot/handlers/owner_ops.py#L834) `router.message(OwnerInput.options, F.text)`
  → `_draft_menu`, `_options`, `_private_owner`, `app.gw.send_message`, `app.repo.now`, `message.answer`, `state.get_data`, `state.set_state`, `state.update_data`
- [`_settings`](../bot/handlers/owner_ops.py#L858)
  → `_FLAGS.items`, `_button`, `_edit`, `_screen`, `app.repo.get_group`, `app.repo.owner.audit`, `app.repo.owner.lock`, `app.repo.register_group`, `app.repo.update_group`

## [bot/handlers/owner_panel.py](../bot/handlers/owner_panel.py)

`OwnerSearch` · query

- [`_authorized`](../bot/handlers/owner_panel.py#L45)
  → `app.owner_confirm.get`, `is_panel_owner`
- [`_edit`](../bot/handlers/owner_panel.py#L58)
  → `app.gw.edit_message`
- [`_groups`](../bot/handlers/owner_panel.py#L65)
  → `app.repo.list_groups`, `owns_group`
- [`can_configure`](../bot/handlers/owner_panel.py#L69)
  → `app.repo.get_group`, `owns_group`
- [`_home_data`](../bot/handlers/owner_panel.py#L76)
  → `_groups`, `app.repo.bot_stats`, `app.repo.list_all_personal_bots`, `app.repo.luna_balance`, `app.repo.now`, `is_main_bot`
- [`open_owner_hub`](../bot/handlers/owner_panel.py#L87)
  → `_home_data`, `app.gw.send_message`, `kb.owner_home_kb`, `texts.owner_home`
- [`_render_home`](../bot/handlers/owner_panel.py#L96)
  → `_edit`, `_home_data`, `kb.owner_home_kb`, `texts.owner_home`
- [`_render_groups`](../bot/handlers/owner_panel.py#L106)
  → `_edit`, `_groups`, `kb.owner_groups_kb`, `texts.owner_groups_list`
- [`_render_group`](../bot/handlers/owner_panel.py#L112)
  → `_edit`, `app.repo.count_trusted`, `app.repo.get_group`, `app.repo.list_bot_groups_by_group`, `can_configure`, `kb.owner_group_kb`, `texts.owner_group_hub`
- [`_render_section`](../bot/handlers/owner_panel.py#L126)
  → `_edit`, `_groups`, `kb.owner_section_kb`, `texts.owner_section_prompt`
- [`_render_punish_groups`](../bot/handlers/owner_panel.py#L138)
  → `_edit`, `_groups`, `kb.owner_punish_kb`, `texts.owner_groups_list`, `texts.owner_punish_groups_prompt`
- [`_rules`](../bot/handlers/owner_panel.py#L146)
  → `app.repo.get_punishment_setting`
- [`_render_punish`](../bot/handlers/owner_panel.py#L160)
  → `_edit`, `_rules`, `_summary`, `app.repo.get_group`, `can_configure`, `kb.punish_kinds_kb`, `require_group`, `texts.owner_punish_overview`
- [`_render_kind`](../bot/handlers/owner_panel.py#L176)
  → `_edit`, `_reset_text`, `_rules`, `app.repo.get_group`, `can_configure`, `kb.punish_kind_kb`, `require_group`, `texts.owner_punish_kind`
- [`_render_level`](../bot/handlers/owner_panel.py#L198)
  → `_edit`, `_rules`, `app.repo.get_group`, `can_configure`, `kb.punish_level_kb`, `require_group`, `texts.owner_punish_level`
- [`_save_level`](../bot/handlers/owner_panel.py#L214)
  → `app.repo.get_punishment_setting`, `app.repo.upsert_punishment_setting`
- [`ow_home`](../bot/handlers/owner_panel.py#L247) `router.callback_query(F.data == 'ow:home')`
  → `_authorized`, `_render_home`, `state.clear`
- [`ow_groups`](../bot/handlers/owner_panel.py#L257) `router.callback_query(F.data == 'ow:g')` `router.callback_query(F.data.startswith('ow:g:'))`
  → `_authorized`, `_render_groups`, `state.clear`
- [`ow_group`](../bot/handlers/owner_panel.py#L276) `router.callback_query(F.data.startswith('ow:o:'))`
  → `_authorized`, `_render_group`, `state.clear`
- [`ow_section`](../bot/handlers/owner_panel.py#L289) `router.callback_query(F.data.startswith('ow:sec:'))`
  → `_authorized`, `_render_section`
- [`ow_toggle`](../bot/handlers/owner_panel.py#L304) `router.callback_query(F.data.startswith('ow:t:'))`
  → `_authorized`, `_render_group`, `app.perms.is_admin`, `app.repo.get_group`, `app.repo.update_group`, `can_configure`, `texts.toggle_full`
- [`ow_punish`](../bot/handlers/owner_panel.py#L337) `router.callback_query(F.data == 'ow:punish')`
  → `_authorized`, `_render_punish_groups`, `state.clear`
- [`ow_punish_group`](../bot/handlers/owner_panel.py#L346) `router.callback_query(F.data.startswith('ow:p:'))`
  → `_authorized`, `_render_punish`
- [`ow_kind`](../bot/handlers/owner_panel.py#L358) `router.callback_query(F.data.startswith('ow:k:'))`
  → `_authorized`, `_render_kind`
- [`ow_level`](../bot/handlers/owner_panel.py#L370) `router.callback_query(F.data.startswith('ow:e:'))`
  → `_authorized`, `_render_level`
- [`ow_level_action`](../bot/handlers/owner_panel.py#L382) `router.callback_query(F.data.startswith('ow:la:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`, `kb.LEVEL_CODE_ACTIONS.get`, `texts.owner_punish_saved`
- [`ow_level_mute`](../bot/handlers/owner_panel.py#L407) `router.callback_query(F.data.startswith('ow:lm:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`, `texts.owner_mute_saved`
- [`ow_level_ban`](../bot/handlers/owner_panel.py#L431) `router.callback_query(F.data.startswith('ow:lb:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`
- [`ow_level_warn_limit`](../bot/handlers/owner_panel.py#L455) `router.callback_query(F.data.startswith('ow:lw:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`
- [`ow_reset`](../bot/handlers/owner_panel.py#L479) `router.callback_query(F.data.startswith('ow:rs:'))`
  → `_authorized`, `_render_kind`, `app.repo.get_punishment_setting`, `app.repo.upsert_punishment_setting`, `can_configure`
- [`ow_trusted_groups`](../bot/handlers/owner_panel.py#L514) `router.callback_query(F.data == 'ow:trusted')`
  → `_authorized`, `_edit`, `_groups`, `kb.owner_pick_group_kb`, `texts.owner_trusted_prompt`
- [`ow_journal_groups`](../bot/handlers/owner_panel.py#L523) `router.callback_query(F.data == 'ow:journal')`
  → `_authorized`, `_edit`, `_groups`, `kb.owner_pick_group_kb`, `texts.owner_journal_prompt`
- [`ow_trusted`](../bot/handlers/owner_panel.py#L532) `router.callback_query(F.data.startswith('ow:tr:'))`
  → `_authorized`, `_edit`, `app.gw.send_message`, `app.tidy.junk`, `can_configure`, `kb.back`, `kb.pick_trusted`, `state.set_state`, `state.update_data`
- [`ow_journal`](../bot/handlers/owner_panel.py#L554) `router.callback_query(F.data.startswith('ow:jl:'))`
  → `_authorized`, `_edit`, `app.gw.send_message`, `app.repo.get_group`, `app.tidy.junk`, `can_configure`, `kb.journal`, `kb.pick_log`, `require_group`, `state.set_state`, `state.update_data`, `texts.journal_view`
- [`ow_economy`](../bot/handlers/owner_panel.py#L575) `router.callback_query(F.data == 'ow:eco')`
  → `_authorized`, `_edit`, `app.repo.list_bot_transactions`, `app.repo.luna_balance`, `kb.owner_economy_kb`, `texts.economy_view`
- [`ow_settings`](../bot/handlers/owner_panel.py#L587) `router.callback_query(F.data == 'ow:set')`
  → `_authorized`, `_edit`, `_memory_mb`, `app.db_path.exists`, `app.db_path.stat`, `app.repo.bot_stats`, `app.repo.now`, `is_main_bot`, `kb.owner_settings_kb`, `texts.owner_stats`
- [`_render_users`](../bot/handlers/owner_panel.py#L625)
  → `_edit`, `_users_markup`, `app.repo.count_bot_users`, `app.repo.list_bot_users`, `state.get_data`, `texts.owner_users_view`
- [`ow_users`](../bot/handlers/owner_panel.py#L636) `router.callback_query(F.data == 'ow:users')` `router.callback_query(F.data.startswith('ow:users:'))`
  → `_authorized`, `_edit`, `_render_users`, `kb._btn`, `kb._kb`, `state.clear`, `state.set_state`, `state.update_data`
- [`owner_user_search`](../bot/handlers/owner_panel.py#L667) `router.message(OwnerSearch.query, F.chat.type == 'private')`
  → `_users_markup`, `app.gw.send_message`, `app.owner_confirm.get`, `app.repo.count_bot_users`, `app.repo.list_bot_users`, `is_panel_owner`, `state.clear`, `state.update_data`, `texts.owner_search_results`
- [`ow_user_detail`](../bot/handlers/owner_panel.py#L694) `router.callback_query(F.data.startswith('ow:usr:'))`
  → `_authorized`, `_edit`, `app.repo.get_group`, `app.repo.list_bot_users`, `app.repo.luna_balance`, `app.repo.user_group_count`, `app.repo.user_punishment_history`, `kb._btn`, `kb._kb`, `texts.owner_user_detail`
- [`audit_owner_group_changes`](../bot/handlers/owner_panel.py#L743)
  → `_authorized`, `app.repo.owner.audit`, `app.repo.owner.lock`

## [bot/handlers/panel.py](../bot/handlers/panel.py)

- [`_authorized`](../bot/handlers/panel.py#L42)
  → `app.repo.get_group`, `can_configure`
- [`_edit`](../bot/handlers/panel.py#L55)
  → `app.gw.edit_message`
- [`_ads_view`](../bot/handlers/panel.py#L62)
  → `app.perms.bot_rights`, `texts.ads_view`
- [`protection_view`](../bot/handlers/panel.py#L71)
  → `app.perms.bot_rights`, `texts.spam_view`
- [`_show_panel`](../bot/handlers/panel.py#L88)
  → `_edit`, `app.perms.bot_rights`, `app.repo.get_group`, `app.repo.list_resources`, `kb.panel`, `require_group`, `texts.panel`
- [`_leave_input`](../bot/handlers/panel.py#L94)
  → `app.tidy.anchor`, `state.clear`, `state.get_state`
- [`connect_from_group`](../bot/handlers/panel.py#L110) `router.callback_query(F.data.startswith('gs:'))`
  → `_edit`, `app.perms.bot_rights`, `app.repo.get_group`, `is_group_owner`, `kb.open_settings`, `texts.setup_done`
- [`not_an_ad`](../bot/handlers/panel.py#L134) `router.callback_query(F.data.startswith('na:'))`
  → `app.gw.edit_message`, `app.ranks.allowed`, `app.repo.add_trusted`, `app.repo.forget_ad_marks`, `app.repo.get_group`, `owns_group`, `texts.not_ad_done`
- [`list_groups`](../bot/handlers/panel.py#L164) `router.callback_query(F.data.regexp('^pg(?::[0-9]{1,6})?$'))`
  → `_edit`, `_leave_input`, `kb.groups`, `state.get_data`, `state.update_data`
- [`open_panel`](../bot/handlers/panel.py#L187) `router.callback_query(F.data.startswith('pn:'))`
  → `_authorized`, `_leave_input`, `_show_panel`, `state.get_data`
- [`panel_action`](../bot/handlers/panel.py#L204) `router.callback_query(F.data.startswith('pa:'))`
  → `_ads_view`, `_authorized`, `_edit`, `_leave_input`, `_parse`, `_show_panel`, `app.confirmations.consume`, `app.confirmations.set`, `app.gw.leave_chat`, `app.gw.send_message`, `app.perms.is_admin`, `app.ranks.staff`, `app.repo.delete_group`, `app.repo.get_group`, `app.repo.list_resources`, `app.repo.update_group`, `app.tidy.junk`, `is_group_owner`, `kb._back_home`, `kb._kb`, `kb.back`, `kb.captcha_presets`, `kb.delete_resources`, `kb.drop_confirm`, `kb.flood_menu`, `kb.journal`, `kb.mute_presets`, `kb.panel_ads`, `kb.panel_back`, `kb.panel_moderation`, `kb.panel_people`, `kb.panel_settings`, `kb.panel_spam`, `kb.pick_log`, `kb.pick_resource`, `kb.pick_trusted`, `kb.prefixes`, `kb.resources_menu`, `kb.to_groups`, `kb.warn_presets`, `require_group`, `state.get_data`, `state.set_state`, `state.update_data`, `texts.ask_captcha`, `texts.ask_mute`, `texts.drop_ask`, `texts.flood_view`, `texts.group_deleted`, `texts.journal_view`, `texts.moderation_view`, `texts.people_view`, `texts.ranks_view`, `texts.resources_view`, `texts.settings_view`, `texts.toggle_note`, `texts.warns_view`
- [`preset_value`](../bot/handlers/panel.py#L439) `router.callback_query(F.data.startswith('pv:'))`
  → `_authorized`, `_edit`, `_show_panel`, `app.repo.get_group`, `app.repo.update_group`, `kb.flood_menu`, `require_group`, `state.clear`, `texts.flood_view`
- [`delete_resource`](../bot/handlers/panel.py#L475) `router.callback_query(F.data.startswith('pd:'))`
  → `_authorized`, `_edit`, `_parse`, `app.repo.delete_resource`, `app.repo.get_group`, `app.repo.list_resources`, `kb.delete_resources`, `kb.resources_menu`, `require_group`, `texts.resources_view`

## [bot/handlers/perms.py](../bot/handlers/perms.py)

- [`permission_detail`](../bot/handlers/perms.py#L74)
  → `_key_of`, `app.gw.send_ephemeral`, `app.ranks.overrides`, `texts.perms_line`
- [`perms_command`](../bot/handlers/perms.py#L90) `router.message(PermsFilter())`
  → `_journal`, `_key_of`, `_tell`, `app.confirmations.set`, `app.gw.send_message`, `app.ranks.of`, `app.ranks.overrides`, `app.ranks.required`, `app.repo.get_group`, `app.tidy.transient`, `kb._btn`, `kb._kb`, `owns_group`, `texts.mod_rank_low`, `texts.perms_line`, `texts.perms_reset`, `texts.perms_set`, `texts.perms_table`
- [`set_permission`](../bot/handlers/perms.py#L156)
  → `app.ranks.required`, `app.repo.replace_permissions`, `texts.mod_rank_low`, `texts.perms_locked`
- [`reset_permissions`](../bot/handlers/perms.py#L177) `router.callback_query(F.data.regexp('^resetperm:[a-zA-Z0-9_-]+:(yes|no)$'))`
  → `_journal`, `app.confirmations.consume`, `app.gw.edit_message`, `app.ranks.of`, `app.ranks.overrides`, `app.ranks.required`, `app.repo.get_group`, `app.repo.replace_permissions`, `owns_group`, `texts.perms_reset`
- [`permissions_view`](../bot/handlers/perms.py#L217)
  → `app.gw.edit_message`, `app.journal.write`, `app.ranks.of`, `app.ranks.overrides`, `app.ranks.required`, `kb._btn`, `kb._kb`, `texts.log_entry`

## [bot/handlers/private.py](../bot/handlers/private.py)

`HelpInput` · query

`PanelInput` · resource, trusted, adallow, captcha, mute, journal

- [`send_panel`](../bot/handlers/private.py#L65)
  → `app.gw.send_message`, `app.perms.bot_rights`, `app.repo.get_group`, `app.repo.list_resources`, `kb.panel`, `require_group`, `texts.panel`
- [`_back_to_panel`](../bot/handlers/private.py#L74)
  → `app.tidy.anchor`, `app.tidy.transient`, `state.clear`, `state.get_state`
- [`start`](../bot/handlers/private.py#L88) `router.message(CommandStart())`
  → `_group_id_from`, `_start_captcha`, `_welcome`, `app.gw.send_message`, `app.repo.get_group`, `app.repo.list_resources`, `app.repo.mark_started`, `app.tidy.anchor`, `can_configure`, `kb.help_inline_kb`, `kb.help_search_kb`, `kb.help_sections_kb`, `owns_group`, `state.clear`, `state.set_state`, `texts.help_inline_prompt`, `texts.help_menu`, `texts.welcome_group`
- [`_welcome`](../bot/handlers/private.py#L170)
  → `app.gw.send_message`, `app.tidy.reset`, `texts.welcome_generic`
- [`_start_captcha`](../bot/handlers/private.py#L177)
  → `app.captcha.issue`, `app.gw.send_message`, `app.repo.get_flood_state`, `app.repo.get_group`, `app.tidy.anchor`, `owns_group`
- [`cancel`](../bot/handlers/private.py#L190) `router.message(F.text.func(kb.menu_text(kb.BTN_CANCEL)))` `router.message(Command('cancel'))`
  → `app.tidy.anchor`, `app.tidy.transient`, `kb.menu_text`, `state.clear`, `state.get_state`
- [`help_cmd`](../bot/handlers/private.py#L202) `router.message(F.text.func(kb.menu_text(kb.BTN_HELP)))` `router.message(Command('help', 'помощь'), F.text.func(lambda t: len(t.split()) == 1))`
  → `app.gw.send_message`, `kb.help_links`, `kb.menu_text`, `state.clear`, `texts.help_private`
- [`help_home_cb`](../bot/handlers/private.py#L223) `router.callback_query(F.data == 'help:home')`
  → `app.gw.edit_message`, `kb.help_links`, `texts.help_private`
- [`help_menu_cb`](../bot/handlers/private.py#L237) `router.callback_query(F.data == 'help:menu')`
  → `app.gw.edit_message`, `kb.help_sections_kb`, `state.clear`, `state.get_state`, `texts.help_menu`
- [`help_search_prompt`](../bot/handlers/private.py#L253) `router.callback_query(F.data == 'help:search')`
  → `app.gw.edit_message`, `kb.help_search_kb`, `state.clear`, `state.set_state`
- [`help_section_cb`](../bot/handlers/private.py#L269) `router.callback_query(F.data.startswith('hs:'))`
  → `app.gw.edit_message`, `kb.help_section_kb`, `texts.help_section`
- [`help_page_cb`](../bot/handlers/private.py#L292) `router.callback_query(F.data.startswith('help:page:'))`
  → `_HELP_QUERIES.get`, `app.gw.edit_message`, `kb.help_results_kb`, `texts.help_page_meta`, `texts.help_results`
- [`home_button`](../bot/handlers/private.py#L325) `router.callback_query(F.data == 'home:show')`
  → `app.gw.delete_message`, `app.gw.send_message`, `state.clear`, `texts.welcome_generic`
- [`buy_luna`](../bot/handlers/private.py#L343) `router.message(Command('buy'))` `router.message(F.text.func(kb.menu_text(kb.BTN_BUY)))`
  → `app.gw.send_message`, `app.repo.luna_balance`, `app.repo.mark_started`, `kb.luna_menu`, `kb.menu_text`, `state.clear`, `texts.luna_home`
- [`command_hint`](../bot/handlers/private.py#L391) `router.message(F.text.func(_hint_query))`
  → `app.gw.send_message`, `kb._btn`, `kb._kb`
- [`help_search`](../bot/handlers/private.py#L405) `router.message(F.text.func(_search_query))`
  → `_search_query`, `_send_help_results`
- [`_send_help_results`](../bot/handlers/private.py#L409)
  → `_remember_help_query`, `app.gw.send_message`, `kb._btn`, `kb._kb`, `kb.help_results_kb`, `texts.help_page_meta`, `texts.help_results`
- [`help_search_input`](../bot/handlers/private.py#L440) `router.message(HelpInput.query, F.text)`
  → `_search_query`, `_send_help_results`, `state.clear`
- [`my_groups`](../bot/handlers/private.py#L448) `router.message(F.text.func(kb.menu_text(kb.BTN_GROUPS)))` `router.message(Command('setup'))`
  → `app.gw.send_message`, `app.repo.mark_started`, `app.tidy.anchor`, `kb.connect_group`, `kb.groups`, `kb.menu_text`, `kb.to_groups`, `state.clear`, `state.update_data`
- [`status`](../bot/handlers/private.py#L476) `router.message(F.text.func(kb.menu_text(kb.BTN_STATUS)))` `router.message(Command('status'))`
  → `app.gw.send_message`, `app.tidy.anchor`, `kb.back`, `kb.connect_group`, `kb.menu_text`, `state.clear`
- [`chat_shared`](../bot/handlers/private.py#L490) `router.message(F.chat_shared)`
  → `_add_resource`, `_set_journal`, `app.gw.send_message`, `app.perms.bot_rights`, `app.perms.is_admin`, `app.repo.get_group`, `app.tidy.transient`, `can_configure`, `is_group_owner`, `state.clear`, `state.get_state`, `texts.error`, `texts.setup_done`
- [`users_shared`](../bot/handlers/private.py#L539) `router.message(F.users_shared)`
  → `_back_to_panel`, `_target_group`, `app.repo.add_trusted`, `app.tidy.transient`, `state.get_state`, `texts.added_trusted`
- [`_target_group`](../bot/handlers/private.py#L560)
  → `app.repo.get_group`, `app.repo.owner.audit`, `app.tidy.anchor`, `app.tidy.transient`, `can_configure`, `owns_group`, `state.clear`, `state.get_data`, `state.get_state`
- [`_set_journal`](../bot/handlers/private.py#L589)
  → `_back_to_panel`, `_target_group`, `app.gw.send_message`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `texts.error`, `texts.journal_test`
- [`_add_resource`](../bot/handlers/private.py#L603)
  → `_back_to_panel`, `_target_group`, `app.repo.add_resource`, `app.tidy.transient`, `texts.added_resource`, `texts.error`
- [`input_resource`](../bot/handlers/private.py#L620) `router.message(PanelInput.resource)`
  → `_add_resource`, `app.tidy.transient`, `texts.error`
- [`input_adallow`](../bot/handlers/private.py#L630) `router.message(PanelInput.adallow)`
  → `_target_group`, `app.gw.send_message`, `app.perms.is_admin`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `kb.panel_ads`, `require_group`, `state.clear`, `texts.ads_view`
- [`input_trusted`](../bot/handlers/private.py#L655) `router.message(PanelInput.trusted)`
  → `_back_to_panel`, `_target_group`, `app.repo.add_trusted`, `app.tidy.transient`, `message.text.strip`, `message.text.strip().isdecimal`, `texts.added_trusted`, `texts.error`
- [`input_captcha`](../bot/handlers/private.py#L707) `router.message(PanelInput.captcha)`
  → `_back_to_panel`, `_target_group`, `_two_ints`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `texts.error`
- [`input_mute`](../bot/handlers/private.py#L722) `router.message(PanelInput.mute)`
  → `_back_to_panel`, `_target_group`, `_two_ints`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `texts.error`
- [`catalog`](../bot/handlers/private.py#L755) `router.callback_query(F.data.regexp('^(catalog|command|aliases):'))`
  → `app.gw.edit_message`, `kb._btn`, `kb._kb`
- [`help_category`](../bot/handlers/private.py#L806) `router.callback_query(F.data.startswith('category:'))`
  → `app.gw.edit_message`, `kb._btn`, `kb._kb`
- [`serialize_owner_dialog`](../bot/handlers/private.py#L824)
  → `app.repo.owner.lock`, `state.get_data`

## [bot/handlers/punishment_panel.py](../bot/handlers/punishment_panel.py)

- [`_auth`](../bot/handlers/punishment_panel.py#L43)
  → `app.repo.get_group`, `can_configure`
- [`_edit`](../bot/handlers/punishment_panel.py#L56)
  → `app.gw.edit_message`
- [`overview`](../bot/handlers/punishment_panel.py#L63)
  → `app.repo.get_group`, `app.repo.get_punishment_setting`, `kb._btn`, `kb._kb`, `require_group`, `texts.punish_overview`
- [`_kind_view`](../bot/handlers/punishment_panel.py#L78)
  → `app.repo.get_group`, `app.repo.get_punishment_setting`, `kb._btn`, `kb._kb`, `require_group`, `texts.punish_kind_view`
- [`_level_view`](../bot/handlers/punishment_panel.py#L110)
  → `app.repo.get_group`, `app.repo.get_punishment_setting`, `kb._btn`, `kb._kb`, `require_group`, `texts.punish_level_view`, `texts.punish_warn_limit_label`
- [`_save_level`](../bot/handlers/punishment_panel.py#L163)
  → `app.repo.get_punishment_setting`, `app.repo.upsert_punishment_setting`
- [`punishment_callback`](../bot/handlers/punishment_panel.py#L194) `router.callback_query(F.data.startswith('pr:'))`
  → `_auth`, `_edit`, `_kind_view`, `_level_view`, `_save_level`, `app.repo.get_punishment_setting`, `app.repo.upsert_punishment_setting`

## [bot/handlers/reports.py](../bot/handlers/reports.py)

- [`report_action`](../bot/handlers/reports.py#L29) `router.callback_query(F.data.startswith('rp:'))`
  → `_name`, `_refresh`, `app.gw.ban`, `app.gw.delete_message`, `app.gw.edit_message`, `app.gw.restrict`, `app.gw.send_message`, `app.journal.write`, `app.perms.bot_rights`, `app.perms.member`, `app.ranks.of`, `app.ranks.required`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.add_punishment`, `app.repo.get_group`, `app.repo.now`, `app.reports.get`, `can_act_on`, `owns_group`, `texts.log_entry`, `texts.mod_bot_rights`, `texts.mod_done`, `texts.mod_rank_low`, `texts.report_dm`, `texts.report_resolved`
- [`_refresh`](../bot/handlers/reports.py#L130)
  → `app.gw.edit_message`

## [bot/handlers/selfcare.py](../bot/handlers/selfcare.py)

- [`_state`](../bot/handlers/selfcare.py#L108)
  → `app.perms.member`, `app.ranks.of`, `app.repo.active_bans`, `app.repo.active_mutes`, `app.repo.active_warns`, `app.repo.get_group`, `app.repo.is_trusted`, `app.repo.now`
- [`_show_card`](../bot/handlers/selfcare.py#L124)
  → `_card_kb`, `_state`, `app.gw.edit_message`, `app.gw.send_message`, `app.repo.get_group`, `require_group`, `texts.self_card`
- [`_show_me`](../bot/handlers/selfcare.py#L148)
  → `_me_text`, `app.duels.icons`, `app.gw.edit_message`, `app.gw.send_message`, `app.repo.duels.stats`, `app.repo.list_personal_bots`, `app.repo.luna_balance`, `app.repo.mark_started`, `app.repo.now`, `app.repo.user_started_at`, `app.repo.user_stats`, `is_developer`, `kb.me_menu`, `texts.me_profile`
- [`me`](../bot/handlers/selfcare.py#L185) `router.message(F.chat.type == 'private', Command('me', 'profile'))` `router.message(F.chat.type == 'private', F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in ME_WORDS | {'мой профиль'}))`
  → `_show_me`
- [`me_button`](../bot/handlers/selfcare.py#L191) `router.callback_query(F.data == 'me')` `router.callback_query(F.data.startswith('me:'))`
  → `_apply`, `_groups_kb`, `_show_card`, `_show_me`, `app.gw.edit_message`, `app.repo.get_group`, `app.repo.list_groups`, `app.repo.owner.audit`, `app.repo.owner.lock`, `is_developer`, `kb.me_back`, `owns_group`, `texts.me_help`, `texts.self_groups`
- [`_apply`](../bot/handlers/selfcare.py#L242)
  → `app.flood.reset`, `app.gw.create_invite`, `app.gw.unban`, `app.gw.unrestrict`, `app.journal.write`, `app.ranks.of`, `app.repo.add_trusted`, `app.repo.clear_warns`, `app.repo.get_group`, `app.repo.now`, `app.repo.remove_ban`, `app.repo.remove_mute`, `app.repo.remove_trusted`, `app.repo.set_flood_state`, `app.repo.set_rank`, `require_group`, `texts.invite_return`, `texts.log_entry`, `texts.self_rank_done`, `texts.self_rank_line`
- [`_admin_text`](../bot/handlers/selfcare.py#L323)
  → `_memory_mb`, `app.db_path.exists`, `app.db_path.stat`, `app.repo.bot_stats`, `app.repo.now`, `texts.admin_menu`
- [`admin_menu`](../bot/handlers/selfcare.py#L333) `router.message(OwnerDM(), Command('admin'))` `router.message(OwnerDM(), F.text.func(kb.menu_text(kb.BTN_ADMIN)))` `router.message(OwnerDM(), F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in ADMIN_WORDS))`
  → `_admin_kb`, `_admin_text`, `app.gw.send_message`, `kb.menu_text`
- [`admin_button`](../bot/handlers/selfcare.py#L338) `router.callback_query(F.data.startswith('ad:'))`
  → `_admin_kb`, `_admin_text`, `app.db_path.exists`, `app.gw.edit_message`, `is_developer`

## [bot/handlers/service.py](../bot/handlers/service.py)

- [`ping`](../bot/handlers/service.py#L76) `router.message(PingFilter())`
  → `_pauses.get`, `_pauses.set`, `app.gw.send_message`, `app.ranks.of`, `app.repo.get_group`, `is_developer`, `owns_group`, `texts.ping`
- [`backup_now`](../bot/handlers/service.py#L102) `router.message(BackupFilter())`
  → `app.db_path.exists`, `app.gw.send_message`, `is_developer`
- [`group_link`](../bot/handlers/service.py#L131) `router.message(LinkFilter())`
  → `_link_pauses.get`, `_link_pauses.set`, `app.gw.send_message`, `app.ranks.of`, `app.repo.get_group`, `app.repo.has_started`, `app.repo.is_trusted`, `app.subs.missing_resources`, `app.tidy.transient`, `kb.open_group`, `owns_group`, `texts.group_link`, `texts.group_link_dm`, `texts.group_link_sent`
