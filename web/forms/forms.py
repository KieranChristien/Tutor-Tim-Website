from flask_wtf import FlaskForm
from wtforms.fields.simple import SubmitField

# ------------------------------------------------------------------------------------------------------
# FORMS
# ------------------------------------------------------------------------------------------------------

class ExampleForm(FlaskForm):
    submit = SubmitField("Submit")
