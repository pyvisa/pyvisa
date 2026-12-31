Raise ``ValueError`` for ASCII data that cannot be parsed when returning a NumPy
array with NumPy < 2.3, instead of silently returning only the values before it.
With every NumPy version, raise it for a blank value between separators and
return an empty array for an empty answer, instead of reading ``-1.0``.
