from django.db import models


class userModel(models.Model):
    name = models.CharField(max_length=50)
    email = models.EmailField()
    passwd = models.CharField(max_length=128)
    cwpasswd = models.CharField(max_length=128, blank=True, default="")
    mobileno = models.CharField(max_length=50, default="", editable=True)
    status = models.CharField(max_length=40, default="", editable=True)

    def  __str__(self):
        return self.email

    class Meta:
        db_table='userregister'


class weightmodel(models.Model):
    filename = models.CharField(max_length=100)
    file = models.FileField(upload_to='files/pdfs/')
    weight=models.CharField(max_length=100)
    rank=models.CharField(max_length=100,default="", editable=False)
    label=models.CharField(max_length=100,default="", editable=False)

    def __str__(self):
        return self.filename
    class Meta:
        db_table='weight'


class Document(models.Model):
    """One searchable document. The full text lives in the database."""
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=100, blank=True, default="", db_index=True)
    source = models.CharField(max_length=30, default="upload")        # upload / folder / newsgroups / wikipedia
    source_url = models.CharField(max_length=500, blank=True, default="")
    file = models.FileField(upload_to='files/pdfs/', blank=True, default="")
    text = models.TextField()
    word_count = models.IntegerField(default=0)
    content_hash = models.CharField(max_length=40, unique=True)       # stops the same text being added twice
    uploaded_by = models.CharField(max_length=100, blank=True, default="")
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    class Meta:
        db_table = 'documents'
        ordering = ['-created']
