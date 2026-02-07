def flatatt(attrs):
    if not attrs:
        return ""
    return "".join(f' {key}="{value}"' for key, value in sorted(attrs.items()))
