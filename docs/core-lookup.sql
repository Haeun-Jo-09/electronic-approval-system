-- Optional school-reviewed migration. Apply in the CORE change lane only.
-- The restricted RPC returns the active student's current academic-term class.
BEGIN;
CREATE OR REPLACE FUNCTION public.approval_lookup_student(p_student_no text)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path = ''
AS $$
 SELECT jsonb_build_object('core_student_id', s.id, 'student_no', s.student_no,
   'name', s.name, 'class_label', c.label, 'grade', c.grade, 'section', c.section)
 FROM core.students s
 LEFT JOIN core.academic_terms t ON t.is_current
 LEFT JOIN core.enrollments e ON e.student_id=s.id AND e.term_id=t.id AND e.left_at IS NULL
 LEFT JOIN core.classes c ON c.id=e.class_id AND c.term_id=e.term_id
 WHERE s.student_no=p_student_no AND s.is_active
$$;
REVOKE ALL ON FUNCTION public.approval_lookup_student(text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.approval_lookup_student(text) TO service_role;
NOTIFY pgrst,'reload schema';
COMMIT;
