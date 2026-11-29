"""Dev tool (not part of the app): builds the interface texts of BabelChat (bc_i18n.py)
and of the BabelWoW addon (Locale.lua) from one table: English and Ukrainian here,
the other languages in i18n.json next to this file.  python gen_i18n.py"""
import os, json

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(os.path.dirname(HERE), 'BabelWoW')
LANGS = ['en', 'uk', 'de', 'fr', 'es', 'it', 'pt', 'ru', 'pl']
NAMES = {'en': 'English', 'uk': 'Українська', 'de': 'Deutsch', 'fr': 'Français', 'es': 'Español',
         'it': 'Italiano', 'pt': 'Português', 'ru': 'Русский', 'pl': 'Polski'}

# key: (English, Ukrainian)
BASE = {
 'hello': ('Welcome!', 'Ласкаво просимо!'),
 'pick': ('Choose your language', 'Обери свою мову'),
 'pick_note': ('It is the language of the addon and the language the chat is translated into.', 'Це мова аддона і мова, на яку перекладається чат.'),
 'intro_title': ('BabelChat: the WoW chat in your language', 'BabelChat: чат WoW твоєю мовою'),
 'intro_1': ('BabelChat lets you read the game chat in your own language. It has two parts that work together.',
             'BabelChat дає читати чат гри рідною мовою. Він має дві частини, які працюють разом.'),
 'intro_2': ('The BabelWoW addon (this one) shows who else uses BabelChat and in which language, explains common MMO phrases (lfg, inv, wts…) right in the chat and passes your chat tabs and colours to the program.',
             'Аддон BabelWoW (цей) показує, хто ще користується BabelChat і якою мовою, пояснює поширені MMO-фрази (lfg, inv, wts…) просто в чаті та передає програмі твої вкладки й кольори чату.'),
 'intro_3': ('The BabelChat program for your PC is a window over the game chat in the same look. It translates every message offline, on your computer: no internet services and no keys. You keep typing in the game as usual.',
             "Програма BabelChat для ПК — це вікно поверх чату гри, яке виглядає так само. Вона перекладає кожне повідомлення офлайн, прямо на твоєму комп'ютері: без інтернет-сервісів і ключів. Пишеш ти в грі, як завжди."),
 'intro_4': ('Your language: %s. Change it any time: the minimap button or /babel.', 'Твоя мова: %s. Змінити її можна будь-коли: кнопка біля мінімапи або /babel.'),
 'start': ('Start', 'Почати'),
 'back': ('Back', 'Назад'),
 'set_title': ('BabelChat settings', 'Налаштування BabelChat'),
 'set_lang': ('Language (addon and translation):', 'Мова (аддона й перекладу):'),
 'set_on': ('Enabled', 'Увімкнено'),
 'set_hide': ('Hide the game chat (the BabelChat window replaces it)', 'Сховати чат гри (його замінює вікно BabelChat)'),
 'set_only': ('Whispers, party and raid: translate only players with BabelChat', 'Шепіт, група й рейд: перекладати лише гравців з BabelChat'),
 'set_only_tip': ('Messages from players without the addon stay as they are. BabelChat sees new players with the addon after /reload.',
                  'Повідомлення гравців без аддона лишаються як є. BabelChat побачить нових гравців з аддоном після /reload.'),
 'set_welcome': ('Show the welcome screen', 'Показати привітання'),
 'set_share': ('Share the collected chat (without names) to improve the translation', 'Ділитися зібраним чатом (без імен), щоб покращувати переклад'),
 'set_share_tip': ('Only public channels, guild and group; never whispers. Player names are removed. You can turn it off at any time. revaddons.com/babelchat/privacy', 'Лише загальні канали, гільдія й група; шепіт ніколи. Імена гравців прибираються. Вимкнути можна будь-коли. revaddons.com/babelchat/privacy'),
 'm_install': ('Install ID: %s (click to copy)', 'ID встановлення: %s (клік — копіювати)'),
 'm_delshare': ('Delete my shared data', 'Видалити мої надіслані дані'),
 'msg_deleted': ('Shared data deleted: %d', 'Надіслані дані видалено: %d'),
 'msg_delerr': ('Could not delete: %s', 'Не вдалося видалити: %s'),
 'tip_left': ('Left click: settings', 'Лівий клік: налаштування'),
 'tip_right': ('Right click: on / off', 'Правий клік: увімкнути / вимкнути'),
 'tip_drag': ('Drag: move the button', 'Перетягни, щоб пересунути кнопку'),
 'on': ('on', 'увімкнено'),
 'off': ('off', 'вимкнено'),
 'msg_lang': ('language: %s', 'мова: %s'),
 'msg_users': ('players with BabelChat met: %d', 'зустрінуто гравців з BabelChat: %d'),
 'help_1': ('/babel - settings', '/babel - налаштування'),
 'help_2': ('/babel lang <code> - language (en uk de fr es it pt ru pl)', '/babel lang <код> - мова (en uk de fr es it pt ru pl)'),
 'help_3': ('/babel users - players with BabelChat you have met', '/babel users - гравці з BabelChat, яких ти зустрів'),
 'help_5': ('/babel welcome - the welcome screen', '/babel welcome - привітання'),
 'm_translate': ('Translate chat into', 'Перекладати чат на'),
 'm_theme': ('Theme', 'Тема'),
 'm_font': ('Font size', 'Розмір шрифту'),
 'm_stamps': ('Timestamps', 'Мітки часу'),
 'm_input': ('Input bar (translate my messages)', 'Поле вводу (переклад моїх повідомлень)'),
 'm_only': ('Whispers, party, raid: only players with BabelChat', 'Шепіт, група, рейд: лише гравці з BabelChat'),
 'm_reload': ('Reload tabs from the game', 'Оновити вкладки з гри'),
 'm_folder': ('Open the BabelChat folder (log, dictionary)', 'Відкрити папку BabelChat (журнал, словник)'),
 'm_close': ('Close BabelChat', 'Закрити BabelChat'),
 'm_plus1': ('Tabs follow your chat in the game:', 'Вкладки повторюють чат гри:'),
 'm_plus2': ('add one there, /reload, then:', 'додай вкладку там, зроби /reload, потім:'),
 'm_mymsg': ('Translate my messages into:', 'Перекладати мої повідомлення на:'),
 'ctx_bad': ('Bad translation (save for review)', 'Поганий переклад (зберегти для розбору)'),
 'ctx_copy': ('Copy the message', 'Копіювати повідомлення'),
 'ctx_copy_tr': ('Copy the translation', 'Копіювати переклад'),
 'ctx_orig': ('Show the original', 'Показати оригінал'),
 'ctx_tr': ('Show the translation', 'Показати переклад'),
 'tip_orig': ('Original:', 'Оригінал:'),
 'm_llm': ('Live translation (language model)', 'Живий переклад (мовна модель)'),
 'dl_llm': ('Live translator: %s %d%%', 'Живий перекладач: %s %d%%'),
 'llm_start': ('Live translator: starting…', 'Живий перекладач: запуск…'),
 'hint': ('Type a message…', 'Напиши повідомлення…'),
 'paste': ('(Ctrl+V in game)', '(Ctrl+V у грі)'),
 'dl': ('Downloading %s→%s…', 'Завантаження %s→%s…'),
}
APP_KEYS = {k for k in BASE if k.startswith(('m_', 'ctx_')) or k in ('hint', 'paste', 'dl', 'tip_orig', 'dl_llm', 'llm_start', 'msg_deleted', 'msg_delerr')}

def table():
    other = json.load(open(os.path.join(HERE, 'i18n.json'), encoding='utf-8'))
    t = {}
    for k, (en, uk) in BASE.items():
        row = {'en': en, 'uk': uk}
        for l in LANGS[2:]:
            v = (other.get(k) or {}).get(l)
            if v and v.count('%s') == en.count('%s') and v.count('%d') == en.count('%d'): row[l] = v
        t[k] = row
    return t

def lua_str(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'

def main():
    t = table()
    with open(os.path.join(HERE, 'bc_i18n.py'), 'w', encoding='utf-8') as f:
        f.write('# Generated by gen_i18n.py - do not edit by hand.\n')
        f.write('NAMES = %r\n' % NAMES)
        f.write('T = {\n')
        for k in sorted(APP_KEYS): f.write(' %r: %r,\n' % (k, t[k]))
        f.write('}\n')
    with open(os.path.join(ADDON, 'Locale.lua'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('-- Copyright (c) 2026 DarthRev1. All rights reserved.\n')
        f.write('-- Interface texts in every language of the addon. Generated by BabelChat/gen_i18n.py - do not edit by hand.\n')
        f.write('local _, ns = ...\n')
        f.write('ns.NAMES = {' + ', '.join('%s = %s' % (l, lua_str(NAMES[l])) for l in LANGS) + '}\n')
        f.write('ns.STR = {\n')
        for k in sorted(set(BASE) - APP_KEYS):
            f.write('  %s = {' % k + ', '.join('%s = %s' % (l, lua_str(v)) for l, v in t[k].items()) + '},\n')
        f.write('}\n')
    missing = [(k, l) for k, row in t.items() for l in LANGS if l not in row]
    print('bc_i18n.py and Locale.lua written;', len(t), 'keys; missing:', missing or 'none')

if __name__ == '__main__':
    main()
