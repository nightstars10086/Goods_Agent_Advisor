from ..schemas import Requirement, RequirementChange


def merge_requirements(current: dict, changes: list[RequirementChange], user_text: str) -> dict:
    """A validated patch modifies only named keys; absent keys are preserved."""
    result = {key: Requirement.model_validate(value).model_dump()
              for key, value in current.items()}
    for change in changes:
        if change.source not in user_text:
            raise ValueError("需求变化缺少当前用户消息中的原文依据")
        if change.operation == "remove":
            result.pop(change.key, None)
        else:
            result[change.key] = Requirement(
                key=change.key, label=change.label, value=change.value,
                priority=change.priority, source=change.source,
            ).model_dump()
    if len(result) > 80:
        raise ValueError("需求项过多")
    return result
