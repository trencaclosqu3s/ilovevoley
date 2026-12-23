from django import template

from ilovevoley.core.mixins import is_tenant_team

register = template.Library()

# Uso: {% if match.home_team|default:match.home_team_text|is_own:tenant %}
register.filter('is_own', is_tenant_team)
