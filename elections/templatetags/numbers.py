import re

from django import template

register = template.Library()


@register.filter
def indian(value):
    """1234567 -> 12,34,567"""
    if value is None:
        return '-'
    head, tail = str(value)[:-3], str(value)[-3:]
    return re.sub(r'(?<=\d)(?=(\d\d)+$)', ',', head) + ',' + tail if head else tail
