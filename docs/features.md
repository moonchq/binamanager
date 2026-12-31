# Карта обработчиков

Внутренняя документация. Статический перечень декораторов и прямых вызовов. Условия в middleware, транзитивные вызовы и покрытие тестами проверяйте отдельно. См. [архитектуру](architecture.md), [переходы](navigation.md) и [сценарии](testing.md).

## [bot/handlers/__init__.py](../bot/handlers/__init__.py)


## [bot/handlers/admin_menu.py](../bot/handlers/admin_menu.py)

- [`developer_entry`](../bot/handlers/admin_menu.py#L30) `router.message(Command('a'))`
  → `app.tidy.transient`, `is_developer`
- [`open_admin_menu`](../bot/handlers/admin_menu.py#L54) `router.message(Command('settings'))` `router.message(F.text.func(_a_filter))`
  → `_from_group`, `_from_private`
- [`_from_group`](../bot/handlers/admin_menu.py#L65)
  → `app.gw.send_ephemeral`, `app.repo.get_group`, `app.tidy.transient`, `can_configure`, `kb.open_group_panel`, `texts.A_OPEN_PANEL`
- [`_from_private`](../bot/handlers/admin_menu.py#L86)
  → `app.gw.send_message`, `app.tidy.anchor`, `kb.connect_group`, `kb.groups`, `texts.choose_group`

## [bot/handlers/captcha.py](../bot/handlers/captcha.py)

- [`captcha_answer`](../bot/handlers/captcha.py#L19) `router.callback_query(F.data.startswith('cap:'))`
  → `app.captcha.answer`, `app.captcha.issue`, `app.guard.captcha_solved`, `app.gw.edit_message`, `app.repo.get_flood_state`, `app.repo.get_group`

## [bot/handlers/commands.py](../bot/handlers/commands.py)

- [`normalize`](../bot/handlers/commands.py#L30)
  → `_welcome`, `app.gw.send_message`, `app.repo.get_group`, `owns_group`
- [`show_id`](../bot/handlers/commands.py#L131) `router.message(Command('id'))`
  → `app.gw.send_message`
- [`shortcut`](../bot/handlers/commands.py#L139) `router.message(F.chat.type.in_({'group', 'supergroup'}), Command('info', 'trustlist', 'stopall', 'rules', *PANELS))`
  → `app.gw.send_ephemeral`, `app.member_actions.set`, `app.mentions.initiator`, `app.mentions.stop`, `app.ranks.allowed`, `app.ranks.of`, `app.ranks.required`, `app.repo.active_warns`, `app.repo.get_group`, `app.repo.now`, `app.repo.trusted_ids`, `can_act_on`, `can_configure`, `kb._btn`, `kb._kb`, `kb.start_link`, `owns_group`
- [`check_subscription`](../bot/handlers/commands.py#L199) `router.callback_query(F.data == 'sub:check')`
  → `app.gw.get_member`, `app.repo.get_group`, `app.repo.list_resources`, `app.subs.invalidate`, `owns_group`
- [`member_action`](../bot/handlers/commands.py#L230) `router.callback_query(F.data.startswith('member:'))`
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
  → `_transcribe`, `_user_name`, `_voice_tasks.add`, `app.guard.handle`, `app.repo.get_group`, `app.repo.migrate_group`, `app.repo.note_member`, `app.repo.remember_username`, `owns_group`
- [`_transcribe`](../bot/handlers/group.py#L188)
  → `app.speech.busy`, `app.speech.fits`, `app.speech.transcribe`, `message.bot.download`, `message.bot.send_message`, `texts.voice_text`

## [bot/handlers/inline.py](../bot/handlers/inline.py)

- [`inline_help`](../bot/handlers/inline.py#L54) `router.inline_query()`
  → `_article`

## [bot/handlers/luna.py](../bot/handlers/luna.py)

- [`_luna_home`](../bot/handlers/luna.py#L24)
  → `app.gw.edit_message`, `app.repo.luna_balance`, `kb.luna_menu`, `texts.luna_home`
- [`luna_callback`](../bot/handlers/luna.py#L33) `router.callback_query(F.data.startswith('luna:'))`
  → `_luna_home`, `app.confirmations.get`, `app.confirmations.pop`, `app.confirmations.set`, `app.gw.edit_message`, `app.repo.luna_balance`, `app.repo.luna_history`, `kb._btn`, `kb.luna_back`, `kb.luna_packs`, `texts.luna_buy`, `texts.luna_history`, `texts.luna_invoice_description`, `texts.luna_invoice_title`
- [`pre_checkout`](../bot/handlers/luna.py#L105) `router.pre_checkout_query()`
- [`paid`](../bot/handlers/luna.py#L117) `router.message(F.successful_payment)`
  → `app.gw.send_message`, `app.repo.luna_balance`, `app.repo.luna_credit`, `kb.luna_menu`, `texts.luna_duplicate`, `texts.luna_paid`, `texts.luna_payment_reason`

## [bot/handlers/members.py](../bot/handlers/members.py)

- [`on_chat_member`](../bot/handlers/members.py#L25) `router.chat_member()`
  → `_track_ban`, `app.perms.invalidate`, `app.repo.get_group`, `app.repo.groups_for_resource`, `app.subs.invalidate`, `owns_group`
- [`on_my_chat_member`](../bot/handlers/members.py#L48) `router.my_chat_member()`
  → `app.gw.migrated_to`, `app.gw.send_message`, `app.perms.invalidate`, `app.repo.delete_group`, `app.repo.get_group`, `app.repo.migrate_group`, `app.repo.remember_bot_adder`, `app.repo.update_group`, `is_group_owner`, `owns_group`, `texts.rights_alert`, `texts.setup_done`
- [`_track_ban`](../bot/handlers/members.py#L105)
  → `_muted`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.forget_member`, `app.repo.note_member`, `app.repo.remember_username`, `app.repo.remove_ban`, `app.repo.remove_mute`

## [bot/handlers/mention_all.py](../bot/handlers/mention_all.py)

`MentionInput` · template, exclusion, allowed

- [`_record`](../bot/handlers/mention_all.py#L104)
  → `_name`, `app.repo.add_mention_log`
- [`mention_all`](../bot/handlers/mention_all.py#L122) `router.message(AllFilter())`
  → `_journal`, `_name`, `_paused.get`, `_paused.pop`, `_paused.set`, `_record`, `_split_template`, `_tell`, `app.mentions.initiator`, `app.mentions.summon`, `app.ranks.of`, `app.ranks.required`, `app.repo.get_group`, `app.repo.get_mention_template`, `app.repo.now`, `app.repo.set_mention_optout`, `owns_group`, `texts.all_coverage`, `texts.all_wait`, `texts.error`, `texts.mod_rank_low`
- [`_panel_auth`](../bot/handlers/mention_all.py#L234)
  → `app.repo.get_group`, `can_configure`
- [`_edit`](../bot/handlers/mention_all.py#L247)
  → `app.gw.edit_message`
- [`_main_view`](../bot/handlers/mention_all.py#L254)
  → `app.mentions.member_count`, `app.ranks.required`, `app.repo.count_group_members`, `app.repo.count_mention_optouts`, `app.repo.get_group`, `app.repo.list_mention_exclusions`, `app.repo.list_mention_templates`, `kb.mention_menu`, `require_group`, `texts.mentions_view`
- [`_templates_view`](../bot/handlers/mention_all.py#L276)
  → `app.repo.get_group`, `app.repo.list_mention_templates`, `kb.mention_templates_kb`, `require_group`, `texts.mentions_templates_view`
- [`_exclusions_view`](../bot/handlers/mention_all.py#L282)
  → `app.repo.count_mention_optouts`, `app.repo.get_group`, `app.repo.list_mention_exclusions`, `kb.mention_exclusions_kb`, `require_group`, `texts.mentions_exclusions_view`
- [`_allowed_view`](../bot/handlers/mention_all.py#L289)
  → `app.ranks.required`, `app.repo.get_group`, `kb.mention_allowed_kb`, `require_group`, `texts.mentions_allowed_view`
- [`_delays_view`](../bot/handlers/mention_all.py#L296)
  → `app.repo.get_group`, `kb.mention_delays_kb`, `require_group`, `texts.mentions_delays_view`
- [`mention_panel_cb`](../bot/handlers/mention_all.py#L302) `router.callback_query(F.data.func(_is_mention_cb))`
  → `_allowed_view`, `_delays_view`, `_edit`, `_exclusions_view`, `_main_view`, `_panel_auth`, `_templates_view`, `app.repo.delete_mention_template`, `app.repo.get_group`, `app.repo.list_mention_logs`, `app.repo.remove_mention_exclusion`, `app.repo.update_group`, `kb.panel_back`, `require_group`, `state.clear`, `state.set_state`, `state.update_data`, `texts.al_exclude_answer`, `texts.mentions_history_view`
- [`_state_group`](../bot/handlers/mention_all.py#L463)
  → `app.tidy.transient`, `can_configure`, `state.clear`, `state.get_data`
- [`_resolve_user`](../bot/handlers/mention_all.py#L474)
  → `app.repo.user_by_username`
- [`_cancel_input`](../bot/handlers/mention_all.py#L491)
  → `app.tidy.transient`, `kb.menu_text`, `state.clear`
- [`_send_mention_panel`](../bot/handlers/mention_all.py#L500)
  → `_allowed_view`, `_exclusions_view`, `_main_view`, `_templates_view`, `app.gw.send_message`
- [`input_template`](../bot/handlers/mention_all.py#L513) `router.message(StateFilter(MentionInput.template), F.chat.type == 'private')`
  → `_cancel_input`, `_send_mention_panel`, `_state_group`, `app.repo.save_mention_template`, `app.tidy.transient`, `state.clear`, `texts.al_template_saved`, `texts.error`
- [`input_exclusion`](../bot/handlers/mention_all.py#L545) `router.message(StateFilter(MentionInput.exclusion), F.chat.type == 'private')`
  → `_cancel_input`, `_resolve_user`, `_send_mention_panel`, `_state_group`, `app.repo.add_mention_exclusion`, `app.tidy.transient`, `state.clear`, `texts.error`
- [`input_allowed`](../bot/handlers/mention_all.py#L570) `router.message(StateFilter(MentionInput.allowed), F.chat.type == 'private')`
  → `_cancel_input`, `_resolve_user`, `_send_mention_panel`, `_state_group`, `app.perms.member`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `state.clear`, `texts.error`, `texts.success`

## [bot/handlers/moderation.py](../bot/handlers/moderation.py)

- [`bot_ads`](../bot/handlers/moderation.py#L54)
  → `app.ads.check`, `app.ads.seen.get`, `app.ads.seen.set`, `app.gw.delete_message`, `app.repo.get_group`, `app.repo.is_trusted`, `app.repo.record_ad_deletion`, `owns_group`
- [`edited_message`](../bot/handlers/moderation.py#L94) `router.edited_message()`
  → `app.guard.check_edit`, `app.repo.get_group`, `owns_group`
- [`_tell`](../bot/handlers/moderation.py#L133)
  → `_name`, `app.gw.send_message`, `app.tidy.transient`
- [`_whisper`](../bot/handlers/moderation.py#L148)
  → `app.gw.send_ephemeral`, `app.tidy.transient`
- [`_resolve_target`](../bot/handlers/moderation.py#L173)
  → `_name`, `_real_reply`, `app.repo.user_by_username`
- [`_bot_allowed`](../bot/handlers/moderation.py#L200)
  → `app.perms.bot_rights`, `texts.mod_bot_rights`
- [`_protected`](../bot/handlers/moderation.py#L209)
  → `app.perms.member`, `app.ranks.of`, `can_act_on`, `texts.mod_target_admin`, `texts.mod_target_bot`, `texts.mod_target_higher`
- [`_journal`](../bot/handlers/moderation.py#L221)
  → `_name`, `app.journal.write`, `texts.log_entry`
- [`moderation`](../bot/handlers/moderation.py#L237) `router.message(ModCommandFilter())`
  → `_add_back`, `_amnesty_ask`, `_delete`, `_info`, `_list_page`, `_report`, `_resolve_target`, `_set_rank`, `_tell`, `app.gw.send_message`, `app.ranks.of`, `app.ranks.required`, `app.repo.get_group`, `app.tidy.transient`, `is_developer`, `owns_group`, `texts.cmd_hint`, `texts.mod_rank_low`
- [`apply_action`](../bot/handlers/moderation.py#L336)
  → `_bot_allowed`, `_journal`, `_known_name`, `_protected`, `_tell`, `_unwarn`, `_warn`, `app.flood.reset`, `app.gw.ban`, `app.gw.restrict`, `app.gw.send_message`, `app.gw.unban`, `app.gw.unrestrict`, `app.ranks.required`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.add_punishment`, `app.repo.add_trusted`, `app.repo.now`, `app.repo.remove_ban`, `app.repo.remove_mute`, `app.repo.remove_trusted`, `app.repo.set_flood_state`, `texts.mod_done`
- [`_delete`](../bot/handlers/moderation.py#L422)
  → `_bot_allowed`, `_journal`, `_name`, `_real_reply`, `_tell`, `app.gw.delete_message`
- [`_warn_settings`](../bot/handlers/moderation.py#L441)
  → `app.repo.get_group`
- [`_warn`](../bot/handlers/moderation.py#L448)
  → `_journal`, `_known_name`, `_tell`, `_warn_settings`, `app.gw.ban`, `app.gw.restrict`, `app.gw.send_message`, `app.repo.active_warns`, `app.repo.add_ban`, `app.repo.add_mute`, `app.repo.add_punishment`, `app.repo.add_warn`, `app.repo.clear_warns`, `app.repo.now`, `texts.punishment_label`, `texts.warn_done`, `texts.warn_limit_hit`
- [`_unwarn`](../bot/handlers/moderation.py#L506)
  → `_journal`, `_tell`, `_warn_settings`, `app.gw.send_message`, `app.repo.active_warns`, `app.repo.now`, `app.repo.remove_last_warn`, `texts.unwarn_done`
- [`_set_rank`](../bot/handlers/moderation.py#L526)
  → `_assignable`, `_journal`, `_tell`, `app.gw.send_message`, `app.ranks.of`, `app.repo.set_rank`, `can_act_on`, `can_assign`, `texts.mod_cant_assign`, `texts.mod_done`, `texts.mod_target_bot`, `texts.mod_target_higher`
- [`_info`](../bot/handlers/moderation.py#L588)
  → `_name`, `_resolve_target`, `_tell`, `_warn_settings`, `app.ranks.of`, `app.ranks.staff`, `app.repo.active_warns`, `app.repo.now`, `texts.rank_info`, `texts.staff_list`, `texts.warns_list`
- [`_list_page`](../bot/handlers/moderation.py#L620)
  → `_warn_settings`, `app.repo.active_bans`, `app.repo.active_mutes`, `app.repo.now`, `app.repo.warned_members`, `kb._btn`, `kb._kb`
- [`list_page`](../bot/handlers/moderation.py#L651) `router.callback_query(F.data.regexp('^lst:[0-9]{1,19}:(banlist|mutelist|warnlist):[0-9]{1,8}$'))`
  → `_list_page`, `app.gw.edit_message`, `app.ranks.allowed`, `app.repo.get_group`, `owns_group`
- [`_add_back`](../bot/handlers/moderation.py#L676)
  → `_journal`, `_name`, `_tell`, `app.gw.create_invite`, `app.gw.send_ephemeral`, `app.gw.send_message`, `app.gw.unban`, `app.perms.bot_rights`, `app.perms.member`, `app.ranks.required`, `app.repo.has_started`, `app.repo.now`, `app.repo.remove_ban`, `app.tidy.transient`, `kb.join_link`, `texts.add_done`, `texts.add_invite_dm`, `texts.add_link_for_admin`, `texts.invite_return`, `texts.mod_bot_rights`, `texts.mod_target_bot`
- [`_amnesty_ask`](../bot/handlers/moderation.py#L732)
  → `_name`, `_tell`, `app.confirmations.set`, `app.repo.active_bans`, `app.tidy.transient`, `kb.amnesty_confirm`, `texts.amnesty_ask`
- [`amnesty_button`](../bot/handlers/moderation.py#L748) `router.callback_query(F.data.startswith('am:'))`
  → `_amnesty_running.add`, `_amnesty_running.discard`, `_name`, `app.confirmations.consume`, `app.gw.delete_message`, `app.gw.send_message`, `app.gw.unban`, `app.journal.write`, `app.ranks.of`, `app.ranks.required`, `app.repo.active_bans`, `app.repo.get_group`, `app.repo.remove_ban`, `owns_group`, `texts.amnesty_done`, `texts.log_entry`, `texts.mod_rank_low`
- [`_report`](../bot/handlers/moderation.py#L813)
  → `_journal`, `_name`, `_real_reply`, `_whisper`, `app.gw.delete_message`, `app.gw.send_message`, `app.ranks.staff`, `app.repo.has_started`, `app.reports.add`, `app.reports.allow`, `app.reports.get`, `kb.report_actions`, `texts.report_dm`, `texts.report_sent`

## [bot/handlers/multibots.py](../bot/handlers/multibots.py)

`BotFlow` · token, confirm, search, retoken, retoken_confirm

- [`_authorized`](../bot/handlers/multibots.py#L53)
  → `_private`
- [`_edit`](../bot/handlers/multibots.py#L60)
  → `app.gw.edit_message`
- [`_owned_bot`](../bot/handlers/multibots.py#L74)
  → `_int_part`, `app.repo.get_personal_bot`
- [`_bots_page`](../bot/handlers/multibots.py#L86)
  → `app.repo.count_bot_groups`, `app.repo.list_personal_bots`
- [`_home_data`](../bot/handlers/multibots.py#L107)
  → `_bots_page`, `app.repo.luna_balance`, `kb.bots_list_kb`, `texts.my_bots`
- [`_render_home`](../bot/handlers/multibots.py#L115)
  → `_edit`, `_home_data`, `state.get_data`
- [`open_my_bots`](../bot/handlers/multibots.py#L130) `router.message(F.chat.type == 'private', Command('multibot'))` `router.message(F.chat.type == 'private', F.text.func(lambda text: isinstance(text, str) and text.strip().lower() == kb.BTN_MULTIBOT.lower()))`
  → `_home_data`, `app.gw.send_message`, `kb.BTN_MULTIBOT.lower`, `state.clear`
- [`mb_home`](../bot/handlers/multibots.py#L139) `router.callback_query(F.data.in_({'mb:home', 'mb:list'}))`
  → `_authorized`, `_render_home`, `state.clear`
- [`mb_list`](../bot/handlers/multibots.py#L148) `router.callback_query(F.data.startswith('mb:list:'))`
  → `_authorized`, `_int_part`, `_render_home`
- [`mb_search`](../bot/handlers/multibots.py#L160) `router.callback_query(F.data == 'mb:search')`
  → `_authorized`, `_edit`, `kb.bot_cancel_kb`, `state.clear`, `state.set_state`
- [`mb_search_input`](../bot/handlers/multibots.py#L170) `router.message(StateFilter(BotFlow.search), F.chat.type == 'private')`
  → `_TOKENISH.search`, `_home_data`, `app.gw.delete_message`, `app.gw.send_message`, `app.tidy.transient`, `state.clear`, `state.update_data`
- [`mb_new`](../bot/handlers/multibots.py#L198) `router.callback_query(F.data == 'mb:new')`
  → `_authorized`, `_edit`, `app.repo.luna_balance`, `kb.bot_new_kb`, `state.clear`, `texts.bot_create_instruction`
- [`mb_add`](../bot/handlers/multibots.py#L208) `router.callback_query(F.data == 'mb:add')`
  → `_authorized`, `_edit`, `app.repo.luna_balance`, `kb.bot_cancel_kb`, `state.clear`, `state.set_state`, `texts.bot_token_wait`, `texts.mb_need_balance`
- [`mb_token`](../bot/handlers/multibots.py#L223) `router.message(StateFilter(BotFlow.token), F.chat.type == 'private')`
  → `_home_data`, `app.cipher.encrypt`, `app.cipher.fingerprint`, `app.gw.delete_message`, `app.gw.send_message`, `app.repo.get_personal_bot_by_telegram_id`, `app.repo.get_personal_bot_by_token_hash`, `app.repo.luna_balance`, `app.tidy.junk`, `app.tidy.transient`, `is_main_bot_token`, `kb.bot_cancel_kb`, `kb.bot_confirm_kb`, `state.clear`, `state.set_state`, `state.update_data`, `texts.bot_confirm`, `texts.bot_token_checking`, `texts.bot_token_invalid`
- [`mb_create`](../bot/handlers/multibots.py#L294) `router.callback_query(F.data.regexp('^mb:create(:|$)'))`
  → `_authorized`, `_edit`, `_render_home`, `app.cipher.decrypt`, `app.repo.luna_balance`, `kb.bot_cancel_kb`, `kb.bot_created_kb`, `state.clear`, `state.get_data`, `state.get_state`, `texts.bot_create_error`, `texts.bot_created`
- [`mb_cancel`](../bot/handlers/multibots.py#L329) `router.callback_query(F.data == 'mb:cancel')`
  → `_authorized`, `_render_home`, `state.clear`
- [`mb_bot`](../bot/handlers/multibots.py#L338) `router.callback_query(F.data.startswith('mb:b:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.count_bot_groups`, `kb.bot_panel_kb`, `state.clear`, `texts.bot_panel`
- [`mb_settings`](../bot/handlers/multibots.py#L351) `router.callback_query(F.data.startswith('mb:set:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `kb.bot_settings_kb`, `state.clear`, `texts.bot_settings_view`
- [`mb_toggle`](../bot/handlers/multibots.py#L363) `router.callback_query(F.data.startswith('mb:t:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `kb.bot_panel_kb`, `kb.bot_settings_kb`, `texts.bot_panel`, `texts.bot_settings_view`
- [`mb_retoken`](../bot/handlers/multibots.py#L388) `router.callback_query(F.data.startswith('mb:rt:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `kb.bot_cancel_kb`, `state.clear`, `state.set_state`, `state.update_data`, `texts.bot_retoken_wait`
- [`mb_retoken_token`](../bot/handlers/multibots.py#L402) `router.message(StateFilter(BotFlow.retoken), F.chat.type == 'private')`
  → `app.cipher.encrypt`, `app.cipher.fingerprint`, `app.gw.delete_message`, `app.gw.send_message`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `app.repo.get_personal_bot_by_telegram_id`, `app.repo.get_personal_bot_by_token_hash`, `app.tidy.junk`, `app.tidy.transient`, `is_main_bot_token`, `kb.bot_cancel_kb`, `kb.bot_panel_kb`, `kb.bot_retoken_confirm_kb`, `state.clear`, `state.get_data`, `state.set_state`, `state.update_data`, `texts.bot_panel`, `texts.bot_retoken_confirm`, `texts.bot_token_checking`, `texts.bot_token_invalid`
- [`mb_retoken_confirm`](../bot/handlers/multibots.py#L482) `router.callback_query(F.data.startswith('mb:rtc:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `_render_home`, `app.cipher.decrypt`, `app.repo.count_bot_groups`, `app.repo.get_personal_bot`, `kb.bot_panel_kb`, `kb.bot_settings_kb`, `state.clear`, `state.get_data`, `state.get_state`, `texts.bot_panel`, `texts.bot_settings_view`, `texts.error`
- [`mb_groups`](../bot/handlers/multibots.py#L519) `router.callback_query(F.data.startswith('mb:g:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.list_bot_groups`, `kb.bot_groups_kb`, `texts.bot_groups_view`
- [`mb_group_remove`](../bot/handlers/multibots.py#L531) `router.callback_query(F.data.startswith('mb:gr:'))`
  → `_authorized`, `_edit`, `app.repo.get_personal_bot`, `app.repo.list_bot_groups`, `app.repo.remove_bot_group`, `kb.bot_groups_kb`, `texts.bot_groups_view`
- [`mb_commands`](../bot/handlers/multibots.py#L554) `router.callback_query(F.data.startswith('mb:cmds:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `kb.bot_commands_kb`, `texts.bot_commands_view`
- [`mb_commands_apply`](../bot/handlers/multibots.py#L566) `router.callback_query(F.data.startswith('mb:cmdapply:'))` `router.callback_query(F.data.startswith('mb:cmdreset:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.multibots.apply_commands`, `app.repo.get_personal_bot`, `kb.bot_commands_kb`, `texts.bot_commands_view`
- [`mb_profile`](../bot/handlers/multibots.py#L586) `router.callback_query(F.data.startswith('mb:prof:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.multibots.get_profile`, `kb.bot_profile_kb`, `texts.bot_profile_view`
- [`mb_profile_apply`](../bot/handlers/multibots.py#L598) `router.callback_query(F.data.startswith('mb:profapply:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.multibots.apply_profile`, `app.multibots.get_profile`, `kb.bot_profile_kb`, `texts.MB_DEFAULT_DESCRIPTION.format`, `texts.MB_SHORT_DESCRIPTION.format`, `texts.bot_profile_view`
- [`mb_stats`](../bot/handlers/multibots.py#L616) `router.callback_query(F.data.startswith('mb:stat:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.count_bot_errors`, `app.repo.count_bot_groups`, `kb.bot_stats_kb`, `texts.bot_stats_view`
- [`mb_errors`](../bot/handlers/multibots.py#L629) `router.callback_query(F.data.startswith('mb:err:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.repo.list_bot_errors`, `kb.bot_errors_kb`, `texts.bot_errors_view`
- [`mb_delete_ask`](../bot/handlers/multibots.py#L641) `router.callback_query(F.data.startswith('mb:da:'))`
  → `_authorized`, `_edit`, `_owned_bot`, `app.confirmations.set`, `kb.bot_delete_kb`, `texts.bot_delete_ask`
- [`mb_delete`](../bot/handlers/multibots.py#L654) `router.callback_query(F.data.startswith('mb:d:'))`
  → `_authorized`, `_edit`, `_home_data`, `_owned_bot`, `app.confirmations.consume`, `state.clear`, `texts.bot_deleted`

## [bot/handlers/owner_panel.py](../bot/handlers/owner_panel.py)

`OwnerSearch` · query

- [`_authorized`](../bot/handlers/owner_panel.py#L54)
  → `is_developer`
- [`_edit`](../bot/handlers/owner_panel.py#L69)
  → `app.gw.edit_message`
- [`_groups`](../bot/handlers/owner_panel.py#L76)
  → `app.repo.list_groups`, `owns_group`
- [`can_configure`](../bot/handlers/owner_panel.py#L80)
  → `app.repo.get_group`, `owns_group`
- [`_home_data`](../bot/handlers/owner_panel.py#L90)
  → `_groups`, `app.repo.bot_stats`, `app.repo.list_all_personal_bots`, `app.repo.luna_balance`, `app.repo.now`, `is_main_bot`
- [`open_owner_hub`](../bot/handlers/owner_panel.py#L101)
  → `_home_data`, `app.gw.send_message`, `kb.owner_home_kb`, `texts.owner_home`
- [`_render_home`](../bot/handlers/owner_panel.py#L110)
  → `_edit`, `_home_data`, `kb.owner_home_kb`, `texts.owner_home`
- [`_render_groups`](../bot/handlers/owner_panel.py#L120)
  → `_edit`, `_groups`, `kb.owner_groups_kb`, `texts.owner_groups_list`
- [`_render_group`](../bot/handlers/owner_panel.py#L126)
  → `_edit`, `app.repo.count_trusted`, `app.repo.get_group`, `app.repo.list_bot_groups_by_group`, `can_configure`, `kb.owner_group_kb`, `texts.owner_group_hub`
- [`_render_section`](../bot/handlers/owner_panel.py#L140)
  → `_edit`, `_groups`, `kb.owner_section_kb`, `texts.owner_section_prompt`
- [`_render_punish_groups`](../bot/handlers/owner_panel.py#L152)
  → `_edit`, `_groups`, `kb.owner_punish_kb`, `texts.owner_groups_list`, `texts.owner_punish_groups_prompt`
- [`_rules`](../bot/handlers/owner_panel.py#L160)
  → `app.repo.get_punishment_setting`
- [`_render_punish`](../bot/handlers/owner_panel.py#L174)
  → `_edit`, `_rules`, `_summary`, `app.repo.get_group`, `can_configure`, `kb.punish_kinds_kb`, `require_group`, `texts.owner_punish_overview`
- [`_render_kind`](../bot/handlers/owner_panel.py#L190)
  → `_edit`, `_reset_text`, `_rules`, `app.repo.get_group`, `can_configure`, `kb.punish_kind_kb`, `require_group`, `texts.owner_punish_kind`
- [`_render_level`](../bot/handlers/owner_panel.py#L212)
  → `_edit`, `_rules`, `app.repo.get_group`, `can_configure`, `kb.punish_level_kb`, `require_group`, `texts.owner_punish_level`
- [`_save_level`](../bot/handlers/owner_panel.py#L228)
  → `app.repo.get_punishment_setting`, `app.repo.upsert_punishment_setting`
- [`ow_home`](../bot/handlers/owner_panel.py#L261) `router.callback_query(F.data == 'ow:home')`
  → `_authorized`, `_render_home`, `state.clear`
- [`ow_groups`](../bot/handlers/owner_panel.py#L271) `router.callback_query(F.data == 'ow:g')` `router.callback_query(F.data.startswith('ow:g:'))`
  → `_authorized`, `_render_groups`, `state.clear`
- [`ow_group`](../bot/handlers/owner_panel.py#L290) `router.callback_query(F.data.startswith('ow:o:'))`
  → `_authorized`, `_render_group`, `state.clear`
- [`ow_section`](../bot/handlers/owner_panel.py#L303) `router.callback_query(F.data.startswith('ow:sec:'))`
  → `_authorized`, `_render_section`
- [`ow_toggle`](../bot/handlers/owner_panel.py#L318) `router.callback_query(F.data.startswith('ow:t:'))`
  → `_authorized`, `_render_group`, `app.perms.is_admin`, `app.repo.get_group`, `app.repo.update_group`, `can_configure`, `texts.toggle_full`
- [`ow_punish`](../bot/handlers/owner_panel.py#L351) `router.callback_query(F.data == 'ow:punish')`
  → `_authorized`, `_render_punish_groups`, `state.clear`
- [`ow_punish_group`](../bot/handlers/owner_panel.py#L360) `router.callback_query(F.data.startswith('ow:p:'))`
  → `_authorized`, `_render_punish`
- [`ow_kind`](../bot/handlers/owner_panel.py#L372) `router.callback_query(F.data.startswith('ow:k:'))`
  → `_authorized`, `_render_kind`
- [`ow_level`](../bot/handlers/owner_panel.py#L384) `router.callback_query(F.data.startswith('ow:e:'))`
  → `_authorized`, `_render_level`
- [`ow_level_action`](../bot/handlers/owner_panel.py#L396) `router.callback_query(F.data.startswith('ow:la:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`, `kb.LEVEL_CODE_ACTIONS.get`, `texts.owner_punish_saved`
- [`ow_level_mute`](../bot/handlers/owner_panel.py#L421) `router.callback_query(F.data.startswith('ow:lm:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`, `texts.owner_mute_saved`
- [`ow_level_ban`](../bot/handlers/owner_panel.py#L445) `router.callback_query(F.data.startswith('ow:lb:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`
- [`ow_level_warn_limit`](../bot/handlers/owner_panel.py#L469) `router.callback_query(F.data.startswith('ow:lw:'))`
  → `_authorized`, `_render_level`, `_save_level`, `can_configure`
- [`ow_reset`](../bot/handlers/owner_panel.py#L493) `router.callback_query(F.data.startswith('ow:rs:'))`
  → `_authorized`, `_render_kind`, `app.repo.get_punishment_setting`, `app.repo.upsert_punishment_setting`, `can_configure`
- [`ow_trusted_groups`](../bot/handlers/owner_panel.py#L528) `router.callback_query(F.data == 'ow:trusted')`
  → `_authorized`, `_edit`, `_groups`, `kb.owner_pick_group_kb`, `texts.owner_trusted_prompt`
- [`ow_journal_groups`](../bot/handlers/owner_panel.py#L537) `router.callback_query(F.data == 'ow:journal')`
  → `_authorized`, `_edit`, `_groups`, `kb.owner_pick_group_kb`, `texts.owner_journal_prompt`
- [`ow_trusted`](../bot/handlers/owner_panel.py#L546) `router.callback_query(F.data.startswith('ow:tr:'))`
  → `_authorized`, `_edit`, `app.gw.send_message`, `app.tidy.junk`, `can_configure`, `kb.back`, `kb.pick_trusted`, `state.set_state`, `state.update_data`
- [`ow_journal`](../bot/handlers/owner_panel.py#L568) `router.callback_query(F.data.startswith('ow:jl:'))`
  → `_authorized`, `_edit`, `app.gw.send_message`, `app.repo.get_group`, `app.tidy.junk`, `can_configure`, `kb.journal`, `kb.pick_log`, `require_group`, `state.set_state`, `state.update_data`, `texts.journal_view`
- [`ow_economy`](../bot/handlers/owner_panel.py#L589) `router.callback_query(F.data == 'ow:eco')`
  → `_authorized`, `_edit`, `app.repo.list_bot_transactions`, `app.repo.luna_balance`, `kb.owner_economy_kb`, `texts.economy_view`
- [`ow_settings`](../bot/handlers/owner_panel.py#L601) `router.callback_query(F.data == 'ow:set')`
  → `_authorized`, `_edit`, `_memory_mb`, `app.db_path.exists`, `app.db_path.stat`, `app.repo.bot_stats`, `app.repo.now`, `is_main_bot`, `kb.owner_settings_kb`, `texts.owner_stats`
- [`_render_users`](../bot/handlers/owner_panel.py#L639)
  → `_edit`, `_users_markup`, `app.repo.count_bot_users`, `app.repo.list_bot_users`, `state.get_data`, `texts.owner_users_view`
- [`ow_users`](../bot/handlers/owner_panel.py#L650) `router.callback_query(F.data == 'ow:users')` `router.callback_query(F.data.startswith('ow:users:'))`
  → `_authorized`, `_edit`, `_render_users`, `kb._btn`, `kb._kb`, `state.clear`, `state.set_state`, `state.update_data`
- [`owner_user_search`](../bot/handlers/owner_panel.py#L681) `router.message(OwnerSearch.query, F.chat.type == 'private')`
  → `_users_markup`, `app.gw.send_message`, `app.repo.count_bot_users`, `app.repo.list_bot_users`, `app.tidy.transient`, `is_developer`, `state.clear`, `state.update_data`, `texts.owner_search_results`
- [`ow_user_detail`](../bot/handlers/owner_panel.py#L702) `router.callback_query(F.data.startswith('ow:usr:'))`
  → `_authorized`, `_edit`, `app.repo.get_group`, `app.repo.list_bot_users`, `app.repo.luna_balance`, `app.repo.user_group_count`, `app.repo.user_punishment_history`, `kb._btn`, `kb._kb`, `texts.owner_user_detail`
- [`owner_word`](../bot/handlers/owner_panel.py#L755) `router.message(F.chat.type == 'private', F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in {texts.OWNER_WORD, texts.OWNER_WORD_ALT}))`
  → `app.tidy.transient`, `is_developer`

## [bot/handlers/panel.py](../bot/handlers/panel.py)

- [`_authorized`](../bot/handlers/panel.py#L32)
  → `app.repo.get_group`, `can_configure`
- [`_edit`](../bot/handlers/panel.py#L45)
  → `app.gw.edit_message`
- [`protection_view`](../bot/handlers/panel.py#L52)
  → `app.perms.bot_rights`, `texts.spam_view`
- [`_show_panel`](../bot/handlers/panel.py#L69)
  → `_edit`, `app.perms.bot_rights`, `app.repo.get_group`, `app.repo.list_resources`, `kb.panel`, `require_group`, `texts.panel`
- [`_leave_input`](../bot/handlers/panel.py#L75)
  → `app.tidy.anchor`, `state.clear`, `state.get_state`
- [`connect_from_group`](../bot/handlers/panel.py#L91) `router.callback_query(F.data.startswith('gs:'))`
  → `_edit`, `app.perms.bot_rights`, `app.repo.get_group`, `is_group_owner`, `kb.open_settings`, `texts.setup_done`
- [`not_an_ad`](../bot/handlers/panel.py#L115) `router.callback_query(F.data.startswith('na:'))`
  → `app.gw.edit_message`, `app.ranks.allowed`, `app.repo.add_trusted`, `app.repo.forget_ad_marks`, `texts.not_ad_done`
- [`list_groups`](../bot/handlers/panel.py#L141) `router.callback_query(F.data.regexp('^pg(?::[0-9]{1,6})?$'))`
  → `_edit`, `_leave_input`, `kb.groups`, `state.get_data`, `state.update_data`
- [`open_panel`](../bot/handlers/panel.py#L164) `router.callback_query(F.data.startswith('pn:'))`
  → `_authorized`, `_leave_input`, `_show_panel`, `state.get_data`
- [`panel_action`](../bot/handlers/panel.py#L181) `router.callback_query(F.data.startswith('pa:'))`
  → `_authorized`, `_edit`, `_leave_input`, `_parse`, `_show_panel`, `app.confirmations.consume`, `app.confirmations.set`, `app.gw.leave_chat`, `app.gw.send_message`, `app.perms.is_admin`, `app.ranks.staff`, `app.repo.delete_group`, `app.repo.get_group`, `app.repo.list_resources`, `app.repo.update_group`, `app.tidy.junk`, `is_group_owner`, `kb._back_home`, `kb._btn`, `kb._kb`, `kb.back`, `kb.captcha_presets`, `kb.delete_resources`, `kb.drop_confirm`, `kb.flood_menu`, `kb.journal`, `kb.mute_presets`, `kb.panel_back`, `kb.panel_moderation`, `kb.panel_people`, `kb.panel_settings`, `kb.panel_spam`, `kb.pick_log`, `kb.pick_resource`, `kb.pick_trusted`, `kb.prefixes`, `kb.resources_menu`, `kb.to_groups`, `kb.warn_presets`, `require_group`, `state.get_data`, `state.set_state`, `state.update_data`, `texts.ask_captcha`, `texts.ask_mute`, `texts.drop_ask`, `texts.flood_view`, `texts.group_deleted`, `texts.journal_view`, `texts.moderation_view`, `texts.people_view`, `texts.ranks_view`, `texts.resources_view`, `texts.settings_view`, `texts.toggle_note`, `texts.warns_view`
- [`preset_value`](../bot/handlers/panel.py#L420) `router.callback_query(F.data.startswith('pv:'))`
  → `_authorized`, `_edit`, `_show_panel`, `app.repo.get_group`, `app.repo.update_group`, `kb.flood_menu`, `require_group`, `state.clear`, `texts.flood_view`
- [`delete_resource`](../bot/handlers/panel.py#L456) `router.callback_query(F.data.startswith('pd:'))`
  → `_authorized`, `_edit`, `_parse`, `app.repo.delete_resource`, `app.repo.get_group`, `app.repo.list_resources`, `kb.delete_resources`, `kb.resources_menu`, `require_group`, `texts.resources_view`

## [bot/handlers/perms.py](../bot/handlers/perms.py)

- [`perms_command`](../bot/handlers/perms.py#L74) `router.message(PermsFilter())`
  → `_journal`, `_key_of`, `_tell`, `app.confirmations.set`, `app.gw.send_message`, `app.ranks.of`, `app.ranks.overrides`, `app.ranks.required`, `app.repo.get_group`, `app.tidy.transient`, `kb._btn`, `kb._kb`, `owns_group`, `texts.mod_rank_low`, `texts.perms_line`, `texts.perms_reset`, `texts.perms_set`, `texts.perms_table`
- [`set_permission`](../bot/handlers/perms.py#L140)
  → `app.ranks.required`, `app.repo.replace_permissions`, `texts.mod_rank_low`, `texts.perms_locked`
- [`reset_permissions`](../bot/handlers/perms.py#L159) `router.callback_query(F.data.regexp('^resetperm:[a-zA-Z0-9_-]+:(yes|no)$'))`
  → `_journal`, `app.confirmations.consume`, `app.gw.edit_message`, `app.ranks.of`, `app.ranks.overrides`, `app.ranks.required`, `app.repo.get_group`, `app.repo.replace_permissions`, `owns_group`, `texts.perms_reset`
- [`permissions_view`](../bot/handlers/perms.py#L196)
  → `app.gw.edit_message`, `app.journal.write`, `app.ranks.of`, `app.ranks.overrides`, `app.ranks.required`, `kb._btn`, `kb._kb`, `texts.log_entry`

## [bot/handlers/private.py](../bot/handlers/private.py)

`PanelInput` · resource, trusted, adallow, captcha, mute, journal

- [`send_panel`](../bot/handlers/private.py#L62)
  → `app.gw.send_message`, `app.perms.bot_rights`, `app.repo.get_group`, `app.repo.list_resources`, `kb.panel`, `require_group`, `texts.panel`
- [`_back_to_panel`](../bot/handlers/private.py#L71)
  → `app.tidy.anchor`, `app.tidy.transient`, `state.clear`, `state.get_state`
- [`start`](../bot/handlers/private.py#L85) `router.message(CommandStart())`
  → `_group_id_from`, `_start_captcha`, `_welcome`, `app.gw.send_message`, `app.repo.blocked_groups_for_user`, `app.repo.get_group`, `app.repo.list_resources`, `app.repo.mark_started`, `app.tidy.anchor`, `can_configure`, `owns_group`, `state.clear`, `texts.welcome_group`
- [`_welcome`](../bot/handlers/private.py#L152)
  → `app.gw.send_message`, `app.tidy.reset`, `texts.welcome_generic`
- [`_start_captcha`](../bot/handlers/private.py#L159)
  → `app.captcha.issue`, `app.gw.send_message`, `app.repo.get_flood_state`, `app.repo.get_group`, `app.tidy.anchor`, `owns_group`
- [`cancel`](../bot/handlers/private.py#L172) `router.message(F.text.func(kb.menu_text(kb.BTN_CANCEL)))` `router.message(Command('cancel'))`
  → `app.tidy.anchor`, `app.tidy.transient`, `kb.menu_text`, `state.clear`, `state.get_state`
- [`help_cmd`](../bot/handlers/private.py#L184) `router.message(F.text.func(kb.menu_text(kb.BTN_HELP)))` `router.message(Command('help', 'помощь'), F.text.func(lambda t: len(t.split()) == 1))`
  → `app.gw.send_message`, `kb.help_links`, `kb.menu_text`, `state.clear`, `texts.help_private`
- [`help_home_cb`](../bot/handlers/private.py#L205) `router.callback_query(F.data == 'help:home')`
  → `app.gw.edit_message`, `kb.help_links`, `texts.help_private`
- [`help_menu_cb`](../bot/handlers/private.py#L219) `router.callback_query(F.data == 'help:menu')`
  → `app.gw.edit_message`, `kb.help_sections_kb`, `texts.help_menu`
- [`help_section_cb`](../bot/handlers/private.py#L233) `router.callback_query(F.data.startswith('hs:'))`
  → `app.gw.edit_message`, `kb.help_section_kb`, `texts.help_section`
- [`help_page_cb`](../bot/handlers/private.py#L256) `router.callback_query(F.data.startswith('help:page:'))`
  → `_HELP_QUERIES.get`, `app.gw.edit_message`, `kb.help_results_kb`, `texts.help_page_meta`, `texts.help_results`
- [`home_button`](../bot/handlers/private.py#L283) `router.callback_query(F.data == 'home:show')`
  → `app.gw.delete_message`, `app.gw.send_message`, `state.clear`, `texts.welcome_generic`
- [`buy_luna`](../bot/handlers/private.py#L301) `router.message(Command('buy'))` `router.message(F.text.func(kb.menu_text(kb.BTN_BUY)))`
  → `app.gw.send_message`, `app.repo.luna_balance`, `app.repo.mark_started`, `kb.luna_menu`, `kb.menu_text`, `state.clear`, `texts.luna_home`
- [`command_hint`](../bot/handlers/private.py#L349) `router.message(F.text.func(_hint_query))`
  → `app.gw.send_message`, `kb._btn`, `kb._kb`
- [`help_search`](../bot/handlers/private.py#L363) `router.message(F.text.func(_search_query))`
  → `_remember_help_query`, `_search_query`, `app.gw.send_message`, `kb._btn`, `kb._kb`, `kb.help_results_kb`, `texts.help_page_meta`, `texts.help_results`
- [`my_groups`](../bot/handlers/private.py#L389) `router.message(F.text.func(kb.menu_text(kb.BTN_GROUPS)))` `router.message(Command('setup'))`
  → `app.gw.send_message`, `app.repo.list_groups`, `app.repo.mark_started`, `app.tidy.anchor`, `is_developer`, `kb.connect_group`, `kb.groups`, `kb.menu_text`, `kb.to_groups`, `state.clear`, `state.update_data`
- [`status`](../bot/handlers/private.py#L420) `router.message(F.text.func(kb.menu_text(kb.BTN_STATUS)))` `router.message(Command('status'))`
  → `app.gw.send_message`, `app.tidy.anchor`, `kb.back`, `kb.connect_group`, `kb.menu_text`, `state.clear`
- [`chat_shared`](../bot/handlers/private.py#L434) `router.message(F.chat_shared)`
  → `_add_resource`, `_set_journal`, `app.gw.send_message`, `app.perms.bot_rights`, `app.perms.is_admin`, `app.repo.get_group`, `app.tidy.transient`, `can_configure`, `is_group_owner`, `state.clear`, `state.get_state`, `texts.error`, `texts.setup_done`
- [`users_shared`](../bot/handlers/private.py#L483) `router.message(F.users_shared)`
  → `_back_to_panel`, `_target_group`, `app.repo.add_trusted`, `app.tidy.transient`, `state.get_state`, `texts.added_trusted`
- [`_target_group`](../bot/handlers/private.py#L504)
  → `app.tidy.anchor`, `app.tidy.transient`, `can_configure`, `state.clear`, `state.get_data`, `state.get_state`
- [`_set_journal`](../bot/handlers/private.py#L520)
  → `_back_to_panel`, `_target_group`, `app.gw.send_message`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `texts.error`, `texts.journal_test`
- [`_add_resource`](../bot/handlers/private.py#L534)
  → `_back_to_panel`, `_target_group`, `app.repo.add_resource`, `app.tidy.transient`, `texts.added_resource`, `texts.error`
- [`input_resource`](../bot/handlers/private.py#L551) `router.message(PanelInput.resource)`
  → `_add_resource`, `app.tidy.transient`, `texts.error`
- [`input_adallow`](../bot/handlers/private.py#L561) `router.message(PanelInput.adallow)`
  → `_back_to_panel`, `_target_group`, `app.perms.is_admin`, `app.repo.update_group`, `app.tidy.transient`, `state.clear`
- [`input_trusted`](../bot/handlers/private.py#L583) `router.message(PanelInput.trusted)`
  → `_back_to_panel`, `_target_group`, `app.repo.add_trusted`, `app.tidy.transient`, `message.text.strip`, `message.text.strip().isdecimal`, `texts.added_trusted`, `texts.error`
- [`input_captcha`](../bot/handlers/private.py#L635) `router.message(PanelInput.captcha)`
  → `_back_to_panel`, `_target_group`, `_two_ints`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `texts.error`
- [`input_mute`](../bot/handlers/private.py#L650) `router.message(PanelInput.mute)`
  → `_back_to_panel`, `_target_group`, `_two_ints`, `app.repo.get_group`, `app.repo.update_group`, `app.tidy.transient`, `require_group`, `texts.error`
- [`catalog`](../bot/handlers/private.py#L683) `router.callback_query(F.data.regexp('^(catalog|command|aliases):'))`
  → `app.gw.edit_message`, `kb._btn`, `kb._kb`
- [`help_category`](../bot/handlers/private.py#L734) `router.callback_query(F.data.startswith('category:'))`
  → `app.gw.edit_message`, `kb._btn`, `kb._kb`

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
  → `_me_text`, `app.gw.edit_message`, `app.gw.send_message`, `app.repo.list_personal_bots`, `app.repo.luna_balance`, `app.repo.mark_started`, `app.repo.user_started_at`, `is_developer`, `kb.me_menu`, `texts.me_profile`
- [`me`](../bot/handlers/selfcare.py#L181) `router.message(F.chat.type == 'private', Command('me', 'profile'))` `router.message(F.chat.type == 'private', F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in ME_WORDS | {'мой профиль'}))`
  → `_show_me`
- [`me_button`](../bot/handlers/selfcare.py#L187) `router.callback_query(F.data == 'me')` `router.callback_query(F.data.startswith('me:'))`
  → `_apply`, `_groups_kb`, `_show_card`, `_show_me`, `app.gw.edit_message`, `app.repo.get_group`, `app.repo.list_groups`, `is_developer`, `kb.me_back`, `owns_group`, `texts.me_help`, `texts.self_groups`
- [`_apply`](../bot/handlers/selfcare.py#L228)
  → `app.flood.reset`, `app.gw.create_invite`, `app.gw.unban`, `app.gw.unrestrict`, `app.journal.write`, `app.ranks.of`, `app.repo.add_trusted`, `app.repo.clear_warns`, `app.repo.get_group`, `app.repo.now`, `app.repo.remove_ban`, `app.repo.remove_mute`, `app.repo.remove_trusted`, `app.repo.set_flood_state`, `app.repo.set_rank`, `require_group`, `texts.invite_return`, `texts.log_entry`, `texts.self_rank_done`, `texts.self_rank_line`
- [`_admin_text`](../bot/handlers/selfcare.py#L310)
  → `_memory_mb`, `app.db_path.exists`, `app.db_path.stat`, `app.repo.bot_stats`, `app.repo.now`, `texts.admin_menu`
- [`admin_menu`](../bot/handlers/selfcare.py#L320) `router.message(OwnerDM(), Command('admin'))` `router.message(OwnerDM(), F.text.func(kb.menu_text(kb.BTN_ADMIN)))` `router.message(OwnerDM(), F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in ADMIN_WORDS))`
  → `_admin_kb`, `_admin_text`, `app.gw.send_message`, `kb.menu_text`
- [`admin_button`](../bot/handlers/selfcare.py#L325) `router.callback_query(F.data.startswith('ad:'))`
  → `_admin_kb`, `_admin_text`, `app.db_path.exists`, `app.gw.edit_message`, `is_developer`

## [bot/handlers/service.py](../bot/handlers/service.py)

- [`ping`](../bot/handlers/service.py#L76) `router.message(PingFilter())`
  → `_pauses.get`, `_pauses.set`, `app.gw.send_message`, `app.ranks.of`, `app.repo.get_group`, `is_developer`, `owns_group`, `texts.ping`
- [`backup_now`](../bot/handlers/service.py#L102) `router.message(BackupFilter())`
  → `app.db_path.exists`, `app.gw.send_message`, `is_developer`
- [`group_link`](../bot/handlers/service.py#L131) `router.message(LinkFilter())`
  → `_link_pauses.get`, `_link_pauses.set`, `app.gw.send_message`, `app.ranks.of`, `app.repo.get_group`, `app.repo.has_started`, `app.repo.is_trusted`, `app.subs.missing_resources`, `app.tidy.transient`, `kb.open_group`, `owns_group`, `texts.group_link`, `texts.group_link_dm`, `texts.group_link_sent`
