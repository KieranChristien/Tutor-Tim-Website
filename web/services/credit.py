from web.models.lesson import Lesson
from web.models.package import StudentPackage


def validate_credit_transaction(
        student_package: StudentPackage,
        lesson: Lesson | None,
) -> None:
    if lesson is None:
        return

    if student_package.student_id != lesson.student_id:
        raise ValueError(
            "The package and lesson must belong to the same student."
        )

    if (
            student_package.package.lesson_type_id
            != lesson.lesson_type_id
    ):
        raise ValueError(
            "The package is not valid for this lesson type."
        )
