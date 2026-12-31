#!/usr/bin/python3
"""Pin Codex in the current user's dock while keeping existing favorites."""
import ast, subprocess as sp, os
if os.geteuid()!=1000:raise SystemExit('run as picasso')
key=['org.gnome.shell','favorite-apps']
old=ast.literal_eval(sp.check_output(['gsettings','get',*key],text=True).replace('@as ',''))
new=['chatgpt.desktop']+[s for s in old if s!='chatgpt.desktop']
if new!=old:sp.run(['gsettings','set',*key,repr(new)],check=True)
sp.run(['xdg-mime','default','chatgpt.desktop','x-scheme-handler/codex'],check=True)
print(sp.check_output(['gsettings','get',*key],text=True).strip())
print(sp.check_output(['xdg-mime','query','default','x-scheme-handler/codex'],text=True).strip())
