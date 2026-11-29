# Pywikibot configuration template for ssab.
# Copy your real values in, then keep git from tracking your edits:
#   git update-index --skip-worktree user-config.py
# Generate a bot password at Special:BotPasswords on the wiki and put it
# in user-passwords.py (see README), chmod 600, never commit it.
family = 'stellasora'
mylang = 'en'
usernames['stellasora']['en'] = '<username>'
user_agent_format = 'ssab/1.0 (Stella Sora Wiki automation; User:<username>)'
password_file = 'user-passwords.py'
put_throttle = 0
get_throttle = 0
