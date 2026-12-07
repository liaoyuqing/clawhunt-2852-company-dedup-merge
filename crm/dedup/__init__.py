"""企业查重（去重识别）。

注意：本包 __init__ 刻意保持空实现，避免 crm.models -> crm.dedup.normalize
-> crm.dedup.company -> crm.models 的循环导入。请直接从子模块导入：

    from crm.dedup.company import find_duplicates, score_pair
    from crm.dedup.normalize import normalize_core_name
"""
